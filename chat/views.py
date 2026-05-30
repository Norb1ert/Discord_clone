import json
import time

from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .forms import ProfileForm, SignUpForm
from .models import Channel, Community, DirectThread, Membership, Message, Profile, Reaction, Role, UserReport, VoicePresence, VoiceSignal


def signup_view(request):
    if request.user.is_authenticated:
        return redirect('app')
    form = SignUpForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        Profile.objects.get_or_create(user=user)
        login(request, user)
        ensure_demo_workspace(user)
        return redirect('app')
    return render(request, 'chat/signup.html', {'form': form})


@login_required
def app_view(request):
    ensure_demo_workspace(request.user)
    mark_online(request.user, True)
    return render(request, 'chat/app.html')


@login_required
def profile_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    form = ProfileForm(request.POST or None, request.FILES or None, instance=profile, user=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('app')
    return render(request, 'chat/profile.html', {'form': form})


@login_required
def logout_view(request):
    mark_online(request.user, False)
    logout(request)
    return redirect('login')


@login_required
@require_GET
def bootstrap(request):
    ensure_demo_workspace(request.user)
    mark_online(request.user, True)
    memberships = Membership.objects.filter(user=request.user).select_related('community').prefetch_related('roles')
    communities = []

    for membership in memberships:
        community = membership.community
        channels = [
            serialize_channel(channel, request.user)
            for channel in community.channels.prefetch_related('allowed_roles', 'members')
        ]
        communities.append({
            'id': community.id,
            'name': community.name,
            'owner_id': community.owner_id,
            'is_owner': community.owner_id == request.user.id,
            'roles': [serialize_role(role) for role in community.roles.all()],
            'my_roles': [role.id for role in membership.roles.all()],
            'permissions': permissions_for(request.user, community),
            'channels': channels,
            'members': [
                serialize_member(item)
                for item in community.memberships.select_related('user').prefetch_related('roles')
            ],
        })

    return JsonResponse({
        'user': serialize_user(request.user),
        'communities': communities,
        'dms': [serialize_thread(thread, request.user) for thread in request.user.direct_threads.prefetch_related('participants')],
    })


@login_required
@require_GET
def messages(request, channel_id):
    channel = get_visible_channel(request.user, channel_id)
    after = int(request.GET.get('after', 0) or 0)
    queryset = channel.messages.filter(id__gt=after).select_related('author').prefetch_related('reactions')[:80]
    return JsonResponse({'messages': [serialize_message(message, request.user) for message in queryset]})


@login_required
@require_POST
def send_message(request, channel_id):
    channel = get_visible_channel(request.user, channel_id)
    if channel.type == Channel.VOICE:
        return JsonResponse({'error': 'Kanal glosowy nie przechowuje wiadomosci tekstowych.'}, status=400)
    membership = get_object_or_404(Membership, user=request.user, community=channel.community)
    if membership.is_blocked:
        return JsonResponse({'error': 'Twoje konto jest zablokowane na tym serwerze.'}, status=403)
    message = create_message(request, author=request.user, channel=channel)
    return JsonResponse({'message': serialize_message(message, request.user)}, status=201)


@login_required
@require_POST
def join_channel(request, channel_id):
    channel = get_object_or_404(Channel.objects.select_related('community'), id=channel_id)
    membership = get_object_or_404(Membership, user=request.user, community=channel.community)
    if membership.is_blocked:
        return JsonResponse({'error': 'Zablokowany uzytkownik nie moze dolaczac do kanalow.'}, status=403)
    channel.members.add(request.user)
    return JsonResponse({'channel': serialize_channel(channel, request.user)})


@login_required
@require_GET
def stream_messages(request, channel_id):
    channel = get_visible_channel(request.user, channel_id)
    if channel.type == Channel.VOICE:
        return JsonResponse({'error': 'Kanal glosowy nie ma strumienia wiadomosci.'}, status=400)
    return stream_queryset(
        request,
        lambda last_id: Message.objects.filter(channel=channel, id__gt=last_id),
    )


@login_required
@require_GET
def dm_messages(request, thread_id):
    thread = get_user_thread(request.user, thread_id)
    after = int(request.GET.get('after', 0) or 0)
    queryset = thread.messages.filter(id__gt=after).select_related('author').prefetch_related('reactions')[:80]
    return JsonResponse({'messages': [serialize_message(message, request.user) for message in queryset]})


@login_required
@require_POST
def send_dm(request, thread_id):
    thread = get_user_thread(request.user, thread_id)
    message = create_message(request, author=request.user, thread=thread)
    return JsonResponse({'message': serialize_message(message, request.user)}, status=201)


@login_required
@require_GET
def stream_dm(request, thread_id):
    thread = get_user_thread(request.user, thread_id)
    return stream_queryset(
        request,
        lambda last_id: Message.objects.filter(dm_thread=thread, id__gt=last_id),
    )


@login_required
@require_POST
def start_dm(request, user_id):
    other = get_object_or_404(User, id=user_id)
    if other == request.user:
        return JsonResponse({'error': 'Nie mozna utworzyc DM z samym soba.'}, status=400)
    existing = request.user.direct_threads.filter(participants=other).first()
    if existing:
        return JsonResponse({'thread': serialize_thread(existing, request.user)})
    thread = DirectThread.objects.create()
    thread.participants.set([request.user, other])
    return JsonResponse({'thread': serialize_thread(thread, request.user)}, status=201)


@login_required
@require_POST
def create_channel(request, community_id):
    community = get_manageable_community(request.user, community_id, 'channels')
    payload = read_payload(request)
    name = (payload.get('name') or '').strip().lower().replace(' ', '-')
    if not name:
        return JsonResponse({'error': 'Podaj nazwe kanalu.'}, status=400)
    channel_type = payload.get('type') if payload.get('type') in dict(Channel.CHANNEL_TYPES) else Channel.TEXT
    channel = Channel.objects.create(
        community=community,
        name=name[:60],
        type=channel_type,
    )
    role_ids = payload.get('allowed_roles') or []
    channel.allowed_roles.set(Role.objects.filter(community=community, id__in=role_ids))
    channel.members.add(request.user)
    return JsonResponse({'channel': serialize_channel(channel, request.user)}, status=201)


@login_required
@require_POST
def create_role(request, community_id):
    community = get_manageable_community(request.user, community_id, 'roles')
    payload = read_payload(request)
    name = (payload.get('name') or '').strip()
    if not name:
        return JsonResponse({'error': 'Podaj nazwe roli.'}, status=400)
    role = Role.objects.create(
        community=community,
        name=name[:40],
        color=(payload.get('color') or '#5865f2')[:7],
        can_manage_roles=bool(payload.get('can_manage_roles')),
        can_manage_channels=bool(payload.get('can_manage_channels')),
        can_manage_messages=bool(payload.get('can_manage_messages')),
        can_block_users=bool(payload.get('can_block_users')),
    )
    return JsonResponse({'role': serialize_role(role)}, status=201)


@login_required
@require_POST
def assign_role(request, community_id):
    community = get_manageable_community(request.user, community_id, 'roles')
    payload = read_payload(request)
    membership = get_object_or_404(Membership, community=community, user_id=payload.get('user_id'))
    role = get_object_or_404(Role, community=community, id=payload.get('role_id'))
    if payload.get('enabled', True):
        membership.roles.add(role)
    else:
        membership.roles.remove(role)
    return JsonResponse({'member': serialize_member(membership)})


@login_required
@require_POST
def block_user(request, community_id):
    community = get_manageable_community(request.user, community_id, 'blocks')
    payload = read_payload(request)
    membership = get_object_or_404(Membership, community=community, user_id=payload.get('user_id'))
    if membership.user_id == community.owner_id:
        return JsonResponse({'error': 'Nie mozna zablokowac wlasciciela.'}, status=400)
    membership.is_blocked = bool(payload.get('blocked', True))
    membership.save(update_fields=['is_blocked'])
    return JsonResponse({'member': serialize_member(membership)})


@login_required
@require_POST
def report_user(request, community_id):
    community = get_object_or_404(Community, id=community_id)
    reporter_membership = get_object_or_404(Membership, user=request.user, community=community)
    if reporter_membership.is_blocked:
        return JsonResponse({'error': 'Zablokowany uzytkownik nie moze wysylac zgloszen.'}, status=403)
    payload = read_payload(request)
    reported_membership = get_object_or_404(Membership, community=community, user_id=payload.get('user_id'))
    if reported_membership.user_id == request.user.id:
        return JsonResponse({'error': 'Nie mozna zglosic samego siebie.'}, status=400)
    reason = (payload.get('reason') or '').strip()
    if not reason:
        return JsonResponse({'error': 'Podaj powod zgloszenia.'}, status=400)
    report = UserReport.objects.create(
        community=community,
        reporter=request.user,
        reported=reported_membership.user,
        reason=reason[:500],
    )
    return JsonResponse({'report': serialize_report(report)}, status=201)


@login_required
@require_POST
def join_voice_channel(request, channel_id):
    channel = get_visible_channel(request.user, channel_id)
    if channel.type != Channel.VOICE:
        return JsonResponse({'error': 'To nie jest kanal glosowy.'}, status=400)
    membership = get_object_or_404(Membership, user=request.user, community=channel.community)
    if membership.is_blocked:
        return JsonResponse({'error': 'Zablokowany uzytkownik nie moze dolaczac do kanalow glosowych.'}, status=403)
    channel.members.add(request.user)
    VoicePresence.objects.filter(user=request.user, channel__community=channel.community).delete()
    clear_voice_signals(channel, request.user)
    VoicePresence.objects.get_or_create(channel=channel, user=request.user)
    return JsonResponse({'channel': serialize_channel(channel, request.user)})


@login_required
@require_POST
def leave_voice_channel(request, channel_id):
    channel = get_visible_channel(request.user, channel_id)
    if channel.type != Channel.VOICE:
        return JsonResponse({'error': 'To nie jest kanal glosowy.'}, status=400)
    VoicePresence.objects.filter(channel=channel, user=request.user).delete()
    clear_voice_signals(channel, request.user)
    return JsonResponse({'channel': serialize_channel(channel, request.user)})


@login_required
@require_GET
def voice_state(request, channel_id):
    channel = get_visible_channel(request.user, channel_id)
    if channel.type != Channel.VOICE:
        return JsonResponse({'error': 'To nie jest kanal glosowy.'}, status=400)
    after = int(request.GET.get('after', 0) or 0)
    signals = VoiceSignal.objects.filter(
        channel=channel,
        recipient=request.user,
        id__gt=after,
    ).select_related('sender').order_by('id')[:80]
    return JsonResponse({
        'channel': serialize_channel(channel, request.user),
        'signals': [serialize_voice_signal(signal) for signal in signals],
    })


@login_required
@require_POST
def voice_signal(request, channel_id):
    channel = get_visible_channel(request.user, channel_id)
    if channel.type != Channel.VOICE:
        return JsonResponse({'error': 'To nie jest kanal glosowy.'}, status=400)
    if not VoicePresence.objects.filter(channel=channel, user=request.user).exists():
        return JsonResponse({'error': 'Dolacz do kanalu glosowego przed wyslaniem sygnalu.'}, status=403)
    payload = read_payload(request)
    recipient = get_object_or_404(User, id=payload.get('recipient_id'))
    if not VoicePresence.objects.filter(channel=channel, user=recipient).exists():
        return JsonResponse({'error': 'Odbiorca nie jest na tym kanale glosowym.'}, status=404)
    signal_type = payload.get('type')
    if signal_type not in dict(VoiceSignal.SIGNAL_TYPES):
        return JsonResponse({'error': 'Nieprawidlowy typ sygnalu.'}, status=400)
    signal = VoiceSignal.objects.create(
        channel=channel,
        sender=request.user,
        recipient=recipient,
        signal_type=signal_type,
        payload=payload.get('payload') or {},
    )
    return JsonResponse({'signal': serialize_voice_signal(signal)}, status=201)


@login_required
@require_POST
def delete_message(request, message_id):
    message = get_object_or_404(Message.objects.select_related('channel__community', 'author'), id=message_id)
    can_delete = message.author_id == request.user.id
    if message.channel:
        can_delete = can_delete or has_permission(request.user, message.channel.community, 'messages')
    if not can_delete:
        return JsonResponse({'error': 'Brak uprawnien do usuniecia wiadomosci.'}, status=403)
    message.is_deleted = True
    message.body = ''
    message.image = None
    message.audio = None
    message.save(update_fields=['is_deleted', 'body', 'image', 'audio'])
    return JsonResponse({'message': serialize_message(message, request.user)})


@login_required
@require_POST
def react_message(request, message_id):
    message = get_object_or_404(Message, id=message_id)
    payload = read_payload(request)
    emoji = (payload.get('emoji') or '👍')[:12]
    reaction, created = Reaction.objects.get_or_create(message=message, user=request.user, emoji=emoji)
    if not created:
        reaction.delete()
    return JsonResponse({'message': serialize_message(Message.objects.get(id=message.id), request.user)})


@login_required
@require_GET
def search(request):
    query = (request.GET.get('q') or '').strip()
    users = []
    channels = []
    if query:
        users = User.objects.filter(username__icontains=query).exclude(id=request.user.id)[:8]
        community_ids = Membership.objects.filter(user=request.user).values_list('community_id', flat=True)
        channels = Channel.objects.filter(community_id__in=community_ids, name__icontains=query)[:8]
    return JsonResponse({
        'users': [serialize_user(user) for user in users],
        'channels': [serialize_channel(channel, request.user) for channel in channels],
    })


def create_message(request, author, channel=None, thread=None):
    payload = read_payload(request)
    body = (payload.get('body') or request.POST.get('body') or '').strip()
    image = request.FILES.get('image')
    audio = request.FILES.get('audio')
    if not body and not image and not audio:
        raise Http404('Wiadomosc nie moze byc pusta.')
    return Message.objects.create(
        channel=channel,
        dm_thread=thread,
        author=author,
        body=body[:1000],
        image=image,
        audio=audio,
    )


def stream_queryset(request, queryset_factory):
    last_id = int(request.GET.get('after', 0) or 0)

    def event_stream():
        nonlocal last_id
        deadline = time.time() + 55
        yield 'event: ready\ndata: {}\n\n'
        while time.time() < deadline:
            new_messages = list(queryset_factory(last_id).select_related('author').prefetch_related('reactions').order_by('id')[:50])
            if new_messages:
                last_id = new_messages[-1].id
                data = json.dumps([serialize_message(message, request.user) for message in new_messages])
                yield f'event: messages\ndata: {data}\n\n'
            else:
                yield ': heartbeat\n\n'
            time.sleep(2)

    response = StreamingHttpResponse(event_stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    return response


def read_payload(request):
    if request.content_type == 'application/json':
        try:
            return json.loads(request.body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            return {}
    return request.POST.dict()


def get_visible_channel(user, channel_id):
    channel = get_object_or_404(Channel.objects.select_related('community'), id=channel_id)
    if not channel.is_visible_for(user):
        raise Http404('Brak dostepu do kanalu.')
    return channel


def get_user_thread(user, thread_id):
    return get_object_or_404(DirectThread.objects.prefetch_related('participants'), id=thread_id, participants=user)


def get_manageable_community(user, community_id, area):
    community = get_object_or_404(Community, id=community_id)
    if community.owner_id == user.id:
        return community
    if area == 'roles' and has_permission(user, community, 'roles'):
        return community
    if area == 'channels' and has_permission(user, community, 'channels'):
        return community
    if area == 'blocks' and has_permission(user, community, 'blocks'):
        return community
    raise Http404('Brak uprawnien.')


def permissions_for(user, community):
    return {
        'roles': has_permission(user, community, 'roles'),
        'channels': has_permission(user, community, 'channels'),
        'messages': has_permission(user, community, 'messages'),
        'blocks': has_permission(user, community, 'blocks'),
    }


def has_permission(user, community, area):
    if community.owner_id == user.id:
        return True
    membership = Membership.objects.filter(user=user, community=community).prefetch_related('roles').first()
    if not membership:
        return False
    checks = {
        'roles': 'can_manage_roles',
        'channels': 'can_manage_channels',
        'messages': 'can_manage_messages',
        'blocks': 'can_block_users',
    }
    return membership.roles.filter(**{checks[area]: True}).exists()


def serialize_user(user):
    profile, _ = Profile.objects.get_or_create(user=user)
    return {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'avatar': profile.avatar.url if profile.avatar else '',
        'bio': profile.bio,
        'online': profile.is_online,
    }


def serialize_role(role):
    return {
        'id': role.id,
        'name': role.name,
        'color': role.color,
        'can_manage_roles': role.can_manage_roles,
        'can_manage_channels': role.can_manage_channels,
        'can_manage_messages': role.can_manage_messages,
        'can_block_users': role.can_block_users,
    }


def serialize_channel(channel, user):
    return {
        'id': channel.id,
        'name': channel.name,
        'type': channel.type,
        'allowed_roles': list(channel.allowed_roles.values_list('id', flat=True)),
        'joined': channel.members.filter(id=user.id).exists(),
        'visible': channel.is_visible_for(user),
        'voice_participants': [
            serialize_user(presence.user)
            for presence in channel.voice_presences.select_related('user', 'user__profile')
        ],
        'in_voice': channel.voice_presences.filter(user=user).exists(),
    }


def serialize_member(membership):
    profile, _ = Profile.objects.get_or_create(user=membership.user)
    return {
        'id': membership.user_id,
        'username': membership.user.username,
        'blocked': membership.is_blocked,
        'online': profile.is_online,
        'avatar': profile.avatar.url if profile.avatar else '',
        'bio': profile.bio,
        'roles': [serialize_role(role) for role in membership.roles.all()],
    }


def serialize_thread(thread, current_user):
    participants = list(thread.participants.all())
    other = next((user for user in participants if user.id != current_user.id), current_user)
    return {'id': thread.id, 'name': other.username, 'user': serialize_user(other)}


def serialize_report(report):
    return {
        'id': report.id,
        'reporter': report.reporter.username,
        'reported': report.reported.username,
        'reason': report.reason,
        'status': report.status,
        'created_at': report.created_at.strftime('%Y-%m-%d %H:%M'),
    }


def serialize_voice_signal(signal):
    return {
        'id': signal.id,
        'type': signal.signal_type,
        'sender_id': signal.sender_id,
        'sender': signal.sender.username,
        'payload': signal.payload,
    }


def serialize_message(message, user):
    reactions = {}
    for reaction in message.reactions.all():
        reactions.setdefault(reaction.emoji, 0)
        reactions[reaction.emoji] += 1
    if message.is_deleted:
        body = 'Wiadomosc usunieta przez moderatora.'
    else:
        body = message.body
    return {
        'id': message.id,
        'author': message.author.username,
        'author_id': message.author_id,
        'body': body,
        'image': message.image.url if message.image else '',
        'audio': message.audio.url if message.audio else '',
        'is_deleted': message.is_deleted,
        'can_delete': message.author_id == user.id or (message.channel and has_permission(user, message.channel.community, 'messages')),
        'reactions': reactions,
        'created_at': message.created_at.strftime('%H:%M'),
    }


def mark_online(user, online):
    profile, _ = Profile.objects.get_or_create(user=user)
    if profile.is_online != online:
        profile.is_online = online
        profile.save(update_fields=['is_online'])


def clear_voice_signals(channel, user):
    VoiceSignal.objects.filter(channel=channel).filter(Q(sender=user) | Q(recipient=user)).delete()


@transaction.atomic
def ensure_demo_workspace(user):
    Profile.objects.get_or_create(user=user)
    community, _ = Community.objects.get_or_create(
        slug='uczelniany-discord',
        defaults={'name': 'Uczelniany Discord', 'owner': user},
    )
    owner_membership, _ = Membership.objects.get_or_create(user=community.owner, community=community)
    admin_role, _ = Role.objects.get_or_create(
        community=community,
        name='Administrator',
        defaults={
            'color': '#ed4245',
            'can_manage_roles': True,
            'can_manage_channels': True,
            'can_manage_messages': True,
            'can_block_users': True,
        },
    )
    moderator_role, _ = Role.objects.get_or_create(
        community=community,
        name='Moderator',
        defaults={'color': '#f0b232', 'can_manage_messages': True, 'can_block_users': True},
    )
    user_role, _ = Role.objects.get_or_create(community=community, name='Uzytkownik', defaults={'color': '#3ba55d'})
    owner_membership.roles.add(admin_role)
    membership, _ = Membership.objects.get_or_create(user=user, community=community)
    if not membership.roles.exists():
        membership.roles.add(admin_role if user == community.owner else user_role)
    general, _ = Channel.objects.get_or_create(community=community, name='ogolny', defaults={'type': Channel.TEXT})
    group, _ = Channel.objects.get_or_create(community=community, name='grupowy', defaults={'type': Channel.TEXT})
    private, _ = Channel.objects.get_or_create(community=community, name='moderacja', defaults={'type': Channel.TEXT})
    voice, _ = Channel.objects.get_or_create(community=community, name='spotkanie-glosowe', defaults={'type': Channel.VOICE})
    private.allowed_roles.add(admin_role, moderator_role)
    for channel in (general, group):
        channel.members.add(user)
    voice.members.add(user)
    private.members.add(community.owner)
    if not Message.objects.filter(channel=general).exists():
        Message.objects.create(channel=general, author=community.owner, body='Witaj w aplikacji komunikacyjnej Django.')


def custom_404(request, exception):
    return render(request, 'chat/404.html', status=404)
