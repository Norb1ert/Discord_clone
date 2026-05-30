const state = {
    user: null,
    community: null,
    channel: null,
    dm: null,
    mode: 'channel',
    lastMessageId: 0,
    stream: null,
    voice: {
        channelId: null,
        localStream: null,
        peers: {},
        pollTimer: null,
        signalCursor: 0,
        muted: false,
        deafened: false,
        status: '',
    },
};

const els = {
    communityName: document.querySelector('#communityName'),
    channelName: document.querySelector('#channelName'),
    channelIcon: document.querySelector('#channelIcon'),
    accessHint: document.querySelector('#accessHint'),
    channelList: document.querySelector('#channelList'),
    dmList: document.querySelector('#dmList'),
    messages: document.querySelector('#messages'),
    messageForm: document.querySelector('#messageForm'),
    messageInput: document.querySelector('#messageInput'),
    imageInput: document.querySelector('#imageInput'),
    audioInput: document.querySelector('#audioInput'),
    memberList: document.querySelector('#memberList'),
    rolePanel: document.querySelector('#rolePanel'),
    roleForm: document.querySelector('#roleForm'),
    channelForm: document.querySelector('#channelForm'),
    roleAssignments: document.querySelector('#roleAssignments'),
    searchInput: document.querySelector('#searchInput'),
    searchResults: document.querySelector('#searchResults'),
};

const csrftoken = document.cookie
    .split('; ')
    .find((row) => row.startsWith('csrftoken='))
    ?.split('=')[1];

function api(path, options = {}) {
    const isForm = options.body instanceof FormData;
    return fetch(path, {
        ...options,
        headers: {
            ...(isForm ? {} : { 'Content-Type': 'application/json' }),
            'X-CSRFToken': csrftoken,
            ...(options.headers || {}),
        },
    }).then(async (response) => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || 'Operacja nie powiodła się.');
        return data;
    });
}

async function boot(keepSelection = false) {
    const data = await api('/api/bootstrap/');
    state.user = data.user;
    state.community = data.communities[0];
    state.dms = data.dms;
    els.communityName.textContent = state.community.name;
    renderChannels();
    renderDms();
    renderMembers();
    renderManagement();
    if (!keepSelection && state.community.channels.length) {
        const firstVisible = state.community.channels.find((channel) => channel.visible);
        if (firstVisible) selectChannel(firstVisible.id);
    }
}

function renderChannels() {
    els.channelList.innerHTML = '';
    state.community.channels.forEach((channel) => {
        const row = document.createElement('div');
        row.className = 'channel-row';
        const button = document.createElement('button');
        const icon = channel.type === 'voice' ? '🔊' : '#';
        button.className = `channel ${state.channel?.id === channel.id && state.mode === 'channel' ? 'active' : ''}`;
        button.textContent = `${icon} ${channel.name}`;
        button.type = 'button';
        button.disabled = !channel.visible;
        button.addEventListener('click', () => selectChannel(channel.id));
        row.append(button);
        if (!channel.joined) {
            const join = document.createElement('button');
            join.className = 'mini-action';
            join.type = 'button';
            join.textContent = 'Dołącz';
            join.addEventListener('click', () => joinChannel(channel.id));
            row.append(join);
        }
        els.channelList.append(row);
    });
}

function renderDms() {
    els.dmList.innerHTML = '';
    state.dms.forEach((thread) => {
        const button = document.createElement('button');
        button.className = `channel ${state.dm?.id === thread.id && state.mode === 'dm' ? 'active' : ''}`;
        button.textContent = `@ ${thread.name}`;
        button.type = 'button';
        button.addEventListener('click', () => selectDm(thread.id));
        els.dmList.append(button);
    });
}

function renderMembers() {
    els.memberList.innerHTML = '';
    state.community.members.forEach((member) => {
        const row = document.createElement('div');
        row.className = `member ${member.blocked ? 'blocked' : ''}`;
        const roles = member.roles.map((role) => role.name).join(', ') || 'bez roli';
        row.innerHTML = `
            <div class="member-head">
                ${member.avatar ? `<img src="${member.avatar}" alt="">` : '<span class="avatar-fallback"></span>'}
                <div><strong>${member.username}</strong><span>${member.online ? 'online' : 'offline'} • ${roles}</span></div>
            </div>
            ${member.bio ? `<p>${escapeHtml(member.bio)}</p>` : ''}
        `;
        const dmButton = document.createElement('button');
        dmButton.className = 'mini-action';
        dmButton.type = 'button';
        dmButton.textContent = 'DM';
        dmButton.addEventListener('click', () => startDm(member.id));
        row.append(dmButton);
        if (member.id !== state.user.id) {
            const reportButton = document.createElement('button');
            reportButton.className = 'mini-action';
            reportButton.type = 'button';
            reportButton.textContent = 'Zgłoś';
            reportButton.addEventListener('click', () => reportUser(member.id));
            row.append(reportButton);
        }
        if (state.community.permissions.blocks && member.id !== state.user.id) {
            const blockButton = document.createElement('button');
            blockButton.className = 'mini-action danger';
            blockButton.type = 'button';
            blockButton.textContent = member.blocked ? 'Odblokuj' : 'Blokuj';
            blockButton.addEventListener('click', () => blockUser(member.id, !member.blocked));
            row.append(blockButton);
        }
        els.memberList.append(row);
    });
}

function renderManagement() {
    const canManage = Object.values(state.community.permissions).some(Boolean);
    els.rolePanel.classList.toggle('hidden', !canManage);
    els.channelForm.classList.toggle('hidden', !state.community.permissions.channels);
    const select = els.channelForm.querySelector('select[name="role"]');
    select.innerHTML = '<option value="">publiczny</option>';
    state.community.roles.forEach((role) => {
        select.insertAdjacentHTML('beforeend', `<option value="${role.id}">tylko ${role.name}</option>`);
    });

    els.roleAssignments.innerHTML = '';
    if (!state.community.permissions.roles) return;
    state.community.members.forEach((member) => {
        const block = document.createElement('div');
        block.className = 'assignment';
        block.innerHTML = `<strong>${member.username}</strong>`;
        state.community.roles.forEach((role) => {
            const label = document.createElement('label');
            label.className = 'check';
            const checked = member.roles.some((item) => item.id === role.id) ? 'checked' : '';
            label.innerHTML = `<input type="checkbox" ${checked}> <span style="color:${role.color}">${role.name}</span>`;
            label.querySelector('input').addEventListener('change', (event) => assignRole(member.id, role.id, event.target.checked));
            block.append(label);
        });
        els.roleAssignments.append(block);
    });
}

async function selectChannel(id) {
    if (state.voice.channelId && state.voice.channelId !== id) {
        await leaveVoice(state.voice.channelId);
    }
    state.mode = 'channel';
    state.dm = null;
    state.channel = state.community.channels.find((channel) => channel.id === id);
    state.lastMessageId = 0;
    els.channelIcon.textContent = state.channel.type === 'voice' ? '🔊' : '#';
    els.channelName.textContent = state.channel.name;
    els.accessHint.textContent = state.channel.type === 'voice'
        ? 'kanał głosowy'
        : (state.channel.allowed_roles.length ? 'kanał prywatny' : 'kanał publiczny');
    els.messages.innerHTML = '';
    renderChannels();
    renderDms();
    closeStream();
    if (state.channel.type === 'voice') {
        els.messageForm.classList.add('hidden');
        renderVoiceChannel();
        return;
    }
    els.messageForm.classList.remove('hidden');
    const data = await api(`/api/channels/${id}/messages/`);
    appendMessages(data.messages);
    openStream(`/api/channels/${id}/stream/`);
}

async function selectDm(id) {
    if (state.voice.channelId) {
        await leaveVoice(state.voice.channelId);
    }
    state.mode = 'dm';
    state.channel = null;
    state.dm = state.dms.find((thread) => thread.id === id);
    state.lastMessageId = 0;
    els.channelIcon.textContent = '@';
    els.channelName.textContent = state.dm.name;
    els.accessHint.textContent = 'wiadomość prywatna';
    els.messages.innerHTML = '';
    renderChannels();
    renderDms();
    closeStream();
    els.messageForm.classList.remove('hidden');
    const data = await api(`/api/dm/${id}/messages/`);
    appendMessages(data.messages);
    openStream(`/api/dm/${id}/stream/`);
}

function renderVoiceChannel() {
    const participants = state.channel.voice_participants || [];
    const participantItems = participants.length
        ? participants.map((user) => `
            <li>
                ${user.avatar ? `<img src="${user.avatar}" alt="">` : '<span class="avatar-fallback"></span>'}
                <span>${escapeHtml(user.username)}${user.id === state.user.id ? ' (Ty)' : ''}</span>
            </li>
        `).join('')
        : '<li class="empty-row">Nikt jeszcze nie jest na kanale.</li>';
    const actionLabel = state.channel.in_voice ? 'Opuść kanał' : 'Dołącz głosowo';
    const mutedLabel = state.voice.muted ? 'Włącz mikrofon' : 'Wycisz mikrofon';
    const deafenedLabel = state.voice.deafened ? 'Włącz dźwięk' : 'Wycisz dźwięk';
    els.messages.innerHTML = `
        <section class="voice-panel">
            <div>
                <h2>${escapeHtml(state.channel.name)}</h2>
                <p>${state.channel.in_voice ? 'Połączono z pokojem głosowym.' : 'Dołącz, aby rozmawiać przez mikrofon.'}</p>
            </div>
            <div class="voice-actions">
                <button class="btn btn-primary" type="button" id="voiceToggle">${actionLabel}</button>
                ${state.channel.in_voice ? `<button class="btn btn-secondary" type="button" id="voiceMute">${mutedLabel}</button>` : ''}
                ${state.channel.in_voice ? `<button class="btn btn-secondary" type="button" id="voiceDeafen">${deafenedLabel}</button>` : ''}
            </div>
            ${state.voice.status ? `<p class="voice-status">${escapeHtml(state.voice.status)}</p>` : ''}
            <ul class="voice-participants">${participantItems}</ul>
            <div id="remoteAudio" class="remote-audio" aria-hidden="true"></div>
        </section>
    `;
    document.querySelector('#voiceToggle').addEventListener('click', () => toggleVoice(state.channel.id, !state.channel.in_voice));
    document.querySelector('#voiceMute')?.addEventListener('click', toggleMute);
    document.querySelector('#voiceDeafen')?.addEventListener('click', toggleDeafen);
    attachRemoteAudioElements();
}

function openStream(path) {
    state.stream = new EventSource(`${path}?after=${state.lastMessageId}`);
    state.stream.addEventListener('messages', (event) => appendMessages(JSON.parse(event.data)));
    state.stream.onerror = () => {
        closeStream();
        setTimeout(() => openStream(path), 1500);
    };
}

function closeStream() {
    if (state.stream) state.stream.close();
    state.stream = null;
}

function appendMessages(messages) {
    messages.forEach((message) => {
        if (message.id <= state.lastMessageId) return;
        state.lastMessageId = message.id;
        const item = document.createElement('article');
        item.className = `message ${message.is_deleted ? 'deleted' : ''}`;
        item.innerHTML = `
            <div><strong>${message.author}</strong><time>${message.created_at}</time></div>
            <p>${escapeHtml(message.body)}</p>
            ${message.image ? `<img class="message-media" src="${message.image}" alt="Załączony obraz">` : ''}
            ${message.audio ? `<audio controls src="${message.audio}"></audio>` : ''}
            <div class="message-actions"></div>
        `;
        const actions = item.querySelector('.message-actions');
        ['👍', '❤️', '😂'].forEach((emoji) => {
            const button = document.createElement('button');
            button.className = 'reaction';
            button.type = 'button';
            button.textContent = `${emoji} ${message.reactions[emoji] || ''}`;
            button.addEventListener('click', () => react(message.id, emoji));
            actions.append(button);
        });
        if (message.can_delete && !message.is_deleted) {
            const del = document.createElement('button');
            del.className = 'reaction danger';
            del.type = 'button';
            del.textContent = 'Usuń';
            del.addEventListener('click', () => deleteMessage(message.id));
            actions.append(del);
        }
        els.messages.append(item);
    });
    els.messages.scrollTop = els.messages.scrollHeight;
}

els.messageForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (!form.get('body') && !els.imageInput.files.length && !els.audioInput.files.length) return;
    const path = state.mode === 'dm'
        ? `/api/dm/${state.dm.id}/messages/send/`
        : `/api/channels/${state.channel.id}/messages/send/`;
    const data = await api(path, { method: 'POST', body: form });
    event.currentTarget.reset();
    appendMessages([data.message]);
});

els.roleForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await api(`/api/communities/${state.community.id}/roles/create/`, {
        method: 'POST',
        body: JSON.stringify({
            name: form.get('name'),
            color: form.get('color'),
            can_manage_roles: form.get('can_manage_roles') === 'on',
            can_manage_channels: form.get('can_manage_channels') === 'on',
            can_manage_messages: form.get('can_manage_messages') === 'on',
            can_block_users: form.get('can_block_users') === 'on',
        }),
    });
    event.currentTarget.reset();
    await boot(true);
});

els.channelForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const role = form.get('role');
    await api(`/api/communities/${state.community.id}/channels/create/`, {
        method: 'POST',
        body: JSON.stringify({
            name: form.get('name'),
            type: form.get('type'),
            allowed_roles: role ? [Number(role)] : [],
        }),
    });
    event.currentTarget.reset();
    await boot();
});

els.searchInput.addEventListener('input', debounce(async () => {
    const query = els.searchInput.value.trim();
    els.searchResults.innerHTML = '';
    if (!query) return;
    const data = await api(`/api/search/?q=${encodeURIComponent(query)}`);
    data.users.forEach((user) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = `@ ${user.username}`;
        button.addEventListener('click', () => startDm(user.id));
        els.searchResults.append(button);
    });
    data.channels.forEach((channel) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = `# ${channel.name}`;
        button.addEventListener('click', () => selectChannel(channel.id));
        els.searchResults.append(button);
    });
}, 250));

async function joinChannel(channelId) {
    await api(`/api/channels/${channelId}/join/`, { method: 'POST', body: JSON.stringify({}) });
    await boot(true);
    selectChannel(channelId);
}

async function assignRole(userId, roleId, enabled) {
    await api(`/api/communities/${state.community.id}/roles/assign/`, {
        method: 'POST',
        body: JSON.stringify({ user_id: userId, role_id: roleId, enabled }),
    });
    await boot(true);
}

async function blockUser(userId, blocked) {
    await api(`/api/communities/${state.community.id}/users/block/`, {
        method: 'POST',
        body: JSON.stringify({ user_id: userId, blocked }),
    });
    await boot(true);
}

async function reportUser(userId) {
    const reason = window.prompt('Powód zgłoszenia użytkownika:');
    if (!reason || !reason.trim()) return;
    await api(`/api/communities/${state.community.id}/users/report/`, {
        method: 'POST',
        body: JSON.stringify({ user_id: userId, reason }),
    });
    els.searchResults.innerHTML = '<span class="notice">Zgłoszenie zostało wysłane do moderacji.</span>';
}

async function toggleVoice(channelId, shouldJoin) {
    if (shouldJoin) await joinVoice(channelId);
    else await leaveVoice(channelId);
}

async function joinVoice(channelId) {
    if (!navigator.mediaDevices?.getUserMedia) {
        state.voice.status = 'Ta przeglądarka nie udostępnia mikrofonu dla tej strony.';
        renderVoiceChannel();
        return;
    }
    try {
        state.voice.status = 'Proszę o dostęp do mikrofonu...';
        renderVoiceChannel();
        state.voice.localStream = await navigator.mediaDevices.getUserMedia({
            audio: {
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true,
            },
            video: false,
        });
        const data = await api(`/api/channels/${channelId}/voice/join/`, { method: 'POST', body: JSON.stringify({}) });
        updateVoiceChannel(data.channel);
        state.voice.channelId = channelId;
        state.voice.signalCursor = 0;
        state.voice.status = 'Łączenie z uczestnikami...';
        reconcileVoicePeers();
        startVoicePolling(channelId);
        renderChannels();
        renderVoiceChannel();
    } catch (error) {
        stopLocalVoice();
        state.voice.status = error.name === 'NotAllowedError'
            ? 'Brak zgody na mikrofon. Zezwól na mikrofon w ustawieniach przeglądarki.'
            : error.message;
        renderVoiceChannel();
    }
}

async function leaveVoice(channelId) {
    stopVoicePolling();
    closeVoicePeers();
    stopLocalVoice();
    state.voice.channelId = null;
    state.voice.signalCursor = 0;
    state.voice.status = '';
    const data = await api(`/api/channels/${channelId}/voice/leave/`, { method: 'POST', body: JSON.stringify({}) });
    updateVoiceChannel(data.channel);
    renderChannels();
    if (state.mode === 'channel' && state.channel?.id === channelId) renderVoiceChannel();
}

function startVoicePolling(channelId) {
    stopVoicePolling();
    pollVoiceState(channelId);
    state.voice.pollTimer = setInterval(() => pollVoiceState(channelId), 1400);
}

function stopVoicePolling() {
    if (state.voice.pollTimer) clearInterval(state.voice.pollTimer);
    state.voice.pollTimer = null;
}

async function pollVoiceState(channelId) {
    if (state.voice.channelId !== channelId) return;
    try {
        const data = await api(`/api/channels/${channelId}/voice/state/?after=${state.voice.signalCursor}`);
        updateVoiceChannel(data.channel);
        data.signals.forEach((signal) => {
            state.voice.signalCursor = Math.max(state.voice.signalCursor, signal.id);
            handleVoiceSignal(signal);
        });
        reconcileVoicePeers();
        if (state.mode === 'channel' && state.channel?.id === channelId) renderVoiceChannel();
    } catch (error) {
        state.voice.status = error.message;
    }
}

function reconcileVoicePeers() {
    if (!state.voice.localStream || !state.channel?.voice_participants) return;
    const activeIds = new Set(state.channel.voice_participants.map((user) => user.id));
    state.channel.voice_participants
        .filter((user) => user.id !== state.user.id)
        .forEach((user) => ensureVoicePeer(user.id, state.user.id < user.id));
    Object.keys(state.voice.peers).forEach((id) => {
        if (!activeIds.has(Number(id))) closeVoicePeer(id);
    });
}

function ensureVoicePeer(userId, shouldOffer = false) {
    if (state.voice.peers[userId]) return state.voice.peers[userId].connection;
    const connection = new RTCPeerConnection({
        iceServers: [{ urls: 'stun:stun.l.google.com:19302' }],
    });
    const peer = { connection, audio: createRemoteAudio(userId), makingOffer: false, pendingCandidates: [] };
    state.voice.peers[userId] = peer;
    state.voice.localStream.getTracks().forEach((track) => connection.addTrack(track, state.voice.localStream));
    connection.onicecandidate = (event) => {
        if (event.candidate) sendVoiceSignal(userId, 'candidate', event.candidate.toJSON());
    };
    connection.ontrack = (event) => {
        peer.audio.srcObject = event.streams[0];
        peer.audio.muted = state.voice.deafened;
        attachRemoteAudioElements();
    };
    connection.onconnectionstatechange = () => {
        if (['failed', 'closed', 'disconnected'].includes(connection.connectionState)) closeVoicePeer(userId);
    };
    if (shouldOffer) createVoiceOffer(userId);
    return connection;
}

async function createVoiceOffer(userId) {
    const peer = state.voice.peers[userId];
    if (!peer || peer.makingOffer) return;
    try {
        peer.makingOffer = true;
        const offer = await peer.connection.createOffer();
        await peer.connection.setLocalDescription(offer);
        await sendVoiceSignal(userId, 'offer', peer.connection.localDescription.toJSON());
    } finally {
        peer.makingOffer = false;
    }
}

async function handleVoiceSignal(signal) {
    if (signal.sender_id === state.user.id || !state.voice.localStream) return;
    const connection = ensureVoicePeer(signal.sender_id, false);
    try {
        if (signal.type === 'offer') {
            await connection.setRemoteDescription(new RTCSessionDescription(signal.payload));
            await flushPendingCandidates(signal.sender_id);
            const answer = await connection.createAnswer();
            await connection.setLocalDescription(answer);
            await sendVoiceSignal(signal.sender_id, 'answer', connection.localDescription.toJSON());
        } else if (signal.type === 'answer') {
            if (connection.signalingState !== 'stable') {
                await connection.setRemoteDescription(new RTCSessionDescription(signal.payload));
                await flushPendingCandidates(signal.sender_id);
            }
        } else if (signal.type === 'candidate') {
            if (connection.remoteDescription) {
                await connection.addIceCandidate(new RTCIceCandidate(signal.payload));
            } else {
                state.voice.peers[signal.sender_id].pendingCandidates.push(signal.payload);
            }
        }
        state.voice.status = 'Połączono. Możesz rozmawiać.';
    } catch (error) {
        state.voice.status = `Problem z połączeniem głosowym: ${error.message}`;
    }
}

async function flushPendingCandidates(userId) {
    const peer = state.voice.peers[userId];
    if (!peer) return;
    while (peer.pendingCandidates.length) {
        await peer.connection.addIceCandidate(new RTCIceCandidate(peer.pendingCandidates.shift()));
    }
}

function sendVoiceSignal(recipientId, type, payload) {
    return api(`/api/channels/${state.voice.channelId}/voice/signal/`, {
        method: 'POST',
        body: JSON.stringify({ recipient_id: recipientId, type, payload }),
    });
}

function updateVoiceChannel(channel) {
    state.channel = channel;
    state.community.channels = state.community.channels.map((item) => (
        item.id === channel.id ? channel : item
    ));
}

function toggleMute() {
    state.voice.muted = !state.voice.muted;
    state.voice.localStream?.getAudioTracks().forEach((track) => {
        track.enabled = !state.voice.muted;
    });
    renderVoiceChannel();
}

function toggleDeafen() {
    state.voice.deafened = !state.voice.deafened;
    Object.values(state.voice.peers).forEach((peer) => {
        peer.audio.muted = state.voice.deafened;
    });
    renderVoiceChannel();
}

function createRemoteAudio(userId) {
    const audio = document.createElement('audio');
    audio.id = `voiceAudio-${userId}`;
    audio.autoplay = true;
    audio.playsInline = true;
    audio.controls = false;
    audio.muted = state.voice.deafened;
    return audio;
}

function attachRemoteAudioElements() {
    const container = document.querySelector('#remoteAudio');
    if (!container) return;
    Object.values(state.voice.peers).forEach((peer) => {
        if (!container.contains(peer.audio)) container.append(peer.audio);
    });
}

function closeVoicePeer(userId) {
    const peer = state.voice.peers[userId];
    if (!peer) return;
    peer.connection.close();
    peer.audio.remove();
    delete state.voice.peers[userId];
}

function closeVoicePeers() {
    Object.keys(state.voice.peers).forEach((userId) => closeVoicePeer(userId));
}

function stopLocalVoice() {
    state.voice.localStream?.getTracks().forEach((track) => track.stop());
    state.voice.localStream = null;
    state.voice.muted = false;
    state.voice.deafened = false;
}

async function startDm(userId) {
    if (userId === state.user.id) return;
    const data = await api(`/api/dm/start/${userId}/`, { method: 'POST', body: JSON.stringify({}) });
    await boot(true);
    state.dms = state.dms.some((thread) => thread.id === data.thread.id) ? state.dms : [...state.dms, data.thread];
    renderDms();
    selectDm(data.thread.id);
}

async function deleteMessage(messageId) {
    await api(`/api/messages/${messageId}/delete/`, { method: 'POST', body: JSON.stringify({}) });
    reloadCurrent();
}

async function react(messageId, emoji) {
    await api(`/api/messages/${messageId}/react/`, { method: 'POST', body: JSON.stringify({ emoji }) });
    reloadCurrent();
}

function reloadCurrent() {
    const id = state.mode === 'dm' ? state.dm.id : state.channel.id;
    if (state.mode === 'dm') selectDm(id);
    else selectChannel(id);
}

function debounce(fn, delay) {
    let timer;
    return (...args) => {
        clearTimeout(timer);
        timer = setTimeout(() => fn(...args), delay);
    };
}

function escapeHtml(value) {
    return String(value || '')
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;')
        .replaceAll("'", '&#039;');
}

boot().catch((error) => {
    els.messages.innerHTML = `<p class="empty">${error.message}</p>`;
});
