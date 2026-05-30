from django.conf import settings
from django.db import models
from django.utils.text import slugify


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    bio = models.CharField(max_length=240, blank=True)
    is_online = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Profile: {self.user}'


class Community(models.Model):
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=90, unique=True, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='owned_communities')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'communities'

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or 'server'
            slug = base
            counter = 2
            while Community.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f'{base}-{counter}'
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Role(models.Model):
    community = models.ForeignKey(Community, on_delete=models.CASCADE, related_name='roles')
    name = models.CharField(max_length=40)
    color = models.CharField(max_length=7, default='#5865f2')
    can_manage_roles = models.BooleanField(default=False)
    can_manage_channels = models.BooleanField(default=False)
    can_manage_messages = models.BooleanField(default=False)
    can_block_users = models.BooleanField(default=False)

    class Meta:
        unique_together = ('community', 'name')
        ordering = ['id']

    def __str__(self):
        return f'{self.community}: {self.name}'


class Membership(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='memberships')
    community = models.ForeignKey(Community, on_delete=models.CASCADE, related_name='memberships')
    roles = models.ManyToManyField(Role, blank=True, related_name='memberships')
    is_blocked = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'community')

    def __str__(self):
        return f'{self.user} in {self.community}'


class Channel(models.Model):
    TEXT = 'text'
    VOICE = 'voice'
    CHANNEL_TYPES = [(TEXT, 'Tekstowy'), (VOICE, 'Glosowy')]

    community = models.ForeignKey(Community, on_delete=models.CASCADE, related_name='channels')
    name = models.CharField(max_length=60)
    type = models.CharField(max_length=10, choices=CHANNEL_TYPES, default=TEXT)
    allowed_roles = models.ManyToManyField(Role, blank=True, related_name='channels')
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='joined_channels')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('community', 'name')
        ordering = ['id']

    def is_visible_for(self, user):
        if user == self.community.owner:
            return True
        if not self.members.filter(id=user.id).exists():
            return False
        if not self.allowed_roles.exists():
            return Membership.objects.filter(user=user, community=self.community).exists()
        return self.allowed_roles.filter(memberships__user=user, memberships__community=self.community).exists()

    def __str__(self):
        return f'#{self.name}'


class VoicePresence(models.Model):
    channel = models.ForeignKey(Channel, on_delete=models.CASCADE, related_name='voice_presences')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='voice_presences')
    joined_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('channel', 'user')
        ordering = ['joined_at']

    def __str__(self):
        return f'{self.user} on {self.channel}'


class VoiceSignal(models.Model):
    OFFER = 'offer'
    ANSWER = 'answer'
    CANDIDATE = 'candidate'
    SIGNAL_TYPES = [(OFFER, 'Offer'), (ANSWER, 'Answer'), (CANDIDATE, 'ICE candidate')]

    channel = models.ForeignKey(Channel, on_delete=models.CASCADE, related_name='voice_signals')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='sent_voice_signals')
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='received_voice_signals')
    signal_type = models.CharField(max_length=12, choices=SIGNAL_TYPES)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.signal_type}: {self.sender} -> {self.recipient}'


class Message(models.Model):
    channel = models.ForeignKey(Channel, on_delete=models.CASCADE, related_name='messages', blank=True, null=True)
    dm_thread = models.ForeignKey('DirectThread', on_delete=models.CASCADE, related_name='messages', blank=True, null=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='messages')
    body = models.TextField(max_length=1000, blank=True)
    image = models.ImageField(upload_to='message_images/', blank=True, null=True)
    audio = models.FileField(upload_to='message_audio/', blank=True, null=True)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f'{self.author}: {self.body[:30]}'


class DirectThread(models.Model):
    participants = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='direct_threads')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return ', '.join(self.participants.values_list('username', flat=True))


class Reaction(models.Model):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name='reactions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reactions')
    emoji = models.CharField(max_length=12)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('message', 'user', 'emoji')


class UserReport(models.Model):
    OPEN = 'open'
    REVIEWED = 'reviewed'
    DISMISSED = 'dismissed'
    STATUS_CHOICES = [
        (OPEN, 'Otwarte'),
        (REVIEWED, 'Sprawdzone'),
        (DISMISSED, 'Odrzucone'),
    ]

    community = models.ForeignKey(Community, on_delete=models.CASCADE, related_name='reports')
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='submitted_reports')
    reported = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='received_reports')
    reason = models.TextField(max_length=500)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=OPEN)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.reporter} reported {self.reported}'
