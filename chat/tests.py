import json

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from .models import Channel, Community, DirectThread, Membership, Message, UserReport, VoicePresence, VoiceSignal
from .views import ensure_demo_workspace


class ChatFlowTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='owner', password='pass12345')
        ensure_demo_workspace(self.owner)
        self.community = Community.objects.get(slug='uczelniany-discord')
        self.general = Channel.objects.get(community=self.community, name='ogolny')

    def test_signup_creates_membership_in_demo_server(self):
        response = self.client.post(reverse('signup'), {
            'username': 'student',
            'email': 'student@example.com',
            'password1': 'StrongPass123',
            'password2': 'StrongPass123',
        })

        self.assertRedirects(response, reverse('app'))
        self.assertTrue(Membership.objects.filter(user__username='student', community=self.community).exists())
        self.assertTrue(User.objects.filter(email='student@example.com').exists())

    def test_signup_rejects_duplicate_email(self):
        User.objects.create_user(username='other', email='student@example.com', password='pass12345')

        response = self.client.post(reverse('signup'), {
            'username': 'student',
            'email': 'student@example.com',
            'password1': 'StrongPass123',
            'password2': 'StrongPass123',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Konto z tym adresem email juz istnieje.')

    def test_authenticated_user_can_send_message_to_visible_channel(self):
        self.client.login(username='owner', password='pass12345')

        response = self.client.post(
            reverse('send_message', args=[self.general.id]),
            data={'body': 'Czesc grupie'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(Message.objects.filter(channel=self.general, body='Czesc grupie').exists())

    def test_private_channel_is_hidden_without_required_role(self):
        student = User.objects.create_user(username='student', password='pass12345')
        ensure_demo_workspace(student)
        private = Channel.objects.get(community=self.community, name='moderacja')
        self.client.login(username='student', password='pass12345')

        response = self.client.get(reverse('messages', args=[private.id]))

        self.assertEqual(response.status_code, 404)

    def test_direct_message_thread_can_be_created_and_used(self):
        student = User.objects.create_user(username='student', password='pass12345')
        ensure_demo_workspace(student)
        self.client.login(username='owner', password='pass12345')

        response = self.client.post(reverse('start_dm', args=[student.id]))
        thread_id = response.json()['thread']['id']
        send_response = self.client.post(
            reverse('send_dm', args=[thread_id]),
            data={'body': 'Prywatna wiadomosc'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(send_response.status_code, 201)
        self.assertTrue(DirectThread.objects.filter(id=thread_id, messages__body='Prywatna wiadomosc').exists())

    def test_moderator_can_delete_message_and_block_user(self):
        moderator = User.objects.create_user(username='mod', password='pass12345')
        student = User.objects.create_user(username='student', password='pass12345')
        ensure_demo_workspace(moderator)
        ensure_demo_workspace(student)
        moderator_membership = Membership.objects.get(user=moderator, community=self.community)
        moderator_role = self.community.roles.get(name='Moderator')
        moderator_membership.roles.add(moderator_role)
        message = Message.objects.create(channel=self.general, author=student, body='Do usuniecia')

        self.client.login(username='mod', password='pass12345')
        delete_response = self.client.post(reverse('delete_message', args=[message.id]))
        block_response = self.client.post(
            reverse('block_user', args=[self.community.id]),
            data={'user_id': student.id, 'blocked': True},
            content_type='application/json',
        )

        message.refresh_from_db()
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(block_response.status_code, 200)
        self.assertTrue(message.is_deleted)
        self.assertTrue(Membership.objects.get(user=student, community=self.community).is_blocked)

    def test_user_can_join_and_leave_voice_channel(self):
        self.client.login(username='owner', password='pass12345')
        voice = Channel.objects.get(community=self.community, name='spotkanie-glosowe')

        join_response = self.client.post(reverse('join_voice_channel', args=[voice.id]))
        leave_response = self.client.post(reverse('leave_voice_channel', args=[voice.id]))

        self.assertEqual(join_response.status_code, 200)
        self.assertTrue(join_response.json()['channel']['in_voice'])
        self.assertEqual(leave_response.status_code, 200)
        self.assertFalse(VoicePresence.objects.filter(channel=voice, user=self.owner).exists())

    def test_voice_signal_can_be_sent_to_channel_participant(self):
        student = User.objects.create_user(username='student', password='pass12345')
        ensure_demo_workspace(student)
        voice = Channel.objects.get(community=self.community, name='spotkanie-glosowe')
        student_client = Client()
        self.client.login(username='owner', password='pass12345')
        student_client.login(username='student', password='pass12345')
        self.client.post(reverse('join_voice_channel', args=[voice.id]))
        student_client.post(reverse('join_voice_channel', args=[voice.id]))

        response = self.client.post(
            reverse('voice_signal', args=[voice.id]),
            data=json.dumps({
                'recipient_id': student.id,
                'type': 'offer',
                'payload': {'type': 'offer', 'sdp': 'test-sdp'},
            }),
            content_type='application/json',
        )
        state_response = student_client.get(reverse('voice_state', args=[voice.id]))

        self.assertEqual(response.status_code, 201)
        self.assertTrue(VoiceSignal.objects.filter(channel=voice, sender=self.owner, recipient=student).exists())
        self.assertEqual(state_response.status_code, 200)
        self.assertEqual(state_response.json()['signals'][0]['payload']['sdp'], 'test-sdp')

    def test_user_can_report_another_member(self):
        student = User.objects.create_user(username='student', password='pass12345')
        ensure_demo_workspace(student)
        self.client.login(username='owner', password='pass12345')

        response = self.client.post(
            reverse('report_user', args=[self.community.id]),
            data={'user_id': student.id, 'reason': 'Spam na kanale'},
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(UserReport.objects.filter(reporter=self.owner, reported=student, reason='Spam na kanale').exists())

    def test_custom_404_page_is_rendered(self):
        response = self.client.get('/nie-ma-takiej-strony/')

        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'Nie znaleziono strony', status_code=404)
