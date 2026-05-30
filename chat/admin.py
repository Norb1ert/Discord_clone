from django.contrib import admin

from .models import Channel, Community, DirectThread, Membership, Message, Profile, Reaction, Role, UserReport, VoicePresence, VoiceSignal


admin.site.register(Community)
admin.site.register(Role)
admin.site.register(Membership)
admin.site.register(Channel)
admin.site.register(Message)
admin.site.register(Profile)
admin.site.register(DirectThread)
admin.site.register(Reaction)
admin.site.register(UserReport)
admin.site.register(VoicePresence)
admin.site.register(VoiceSignal)
