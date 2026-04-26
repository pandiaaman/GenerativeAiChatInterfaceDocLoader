/* GenAI Chat Interface — front-end controller. */
(function () {
    'use strict';

    const state = { isProcessing: false, quota: null };
    // ---- DOM helpers --------------------------------------------------------
    const $ = (id) => document.getElementById(id);

    function escapeHtml(value) {
        return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
            '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
        }[ch]));
    }

    /** Convert a plain-text message to safe HTML with light formatting. */
    function formatMessage(message) {
        const safe = escapeHtml(message);
        return safe
            .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
            .replace(/`([^`]+)`/g, '<code>$1</code>')
            .replace(/\n{2,}/g, '</p><p>')
            .replace(/\n/g, '<br>')
            .replace(/^/, '<p>')
            .replace(/$/, '</p>');
    }

    function showLoading() { $('loadingModal').classList.remove('hidden'); }
    function hideLoading() { $('loadingModal').classList.add('hidden'); }

    function showNotification(message, type) {
        const notification = document.createElement('div');
        const palette = type === 'error'   ? 'bg-red-600 text-white'
                      : type === 'success' ? 'bg-green-600 text-white'
                      :                      'bg-blue-600 text-white';
        notification.className = 'fixed top-4 right-4 p-4 rounded-lg shadow-lg z-40 ' + palette;
        notification.textContent = message;
        document.body.appendChild(notification);
        setTimeout(() => notification.remove(), 3000);
    }

    function scrollToBottom() {
        const c = $('chatContainer');
        c.scrollTop = c.scrollHeight;
    }

    // ---- API calls ----------------------------------------------------------
    async function apiJson(path, options) {
        const res = await fetch(path, options);
        let data = {};
        try { data = await res.json(); } catch (_) { /* ignore */ }
        if (data && data.quota) applyQuota(data.quota);
        return { ok: res.ok, status: res.status, data };
    }

    // ---- Quota --------------------------------------------------------------
    function pct(used, limit) {
        if (!limit) return 0;
        return Math.min(100, Math.round((used / limit) * 100));
    }

    function setBar(barId, labelId, used, limit) {
        const ratio = pct(used, limit);
        const bar = $(barId);
        const label = $(labelId);
        if (label) label.textContent = `${used} / ${limit}`;
        if (bar) {
            bar.style.width = ratio + '%';
            bar.classList.remove('bg-blue-500', 'bg-yellow-500', 'bg-red-500');
            bar.classList.add(ratio >= 100 ? 'bg-red-500' : ratio >= 80 ? 'bg-yellow-500' : 'bg-blue-500');
        }
    }

    function applyQuota(q) {
        if (!q) return;
        state.quota = q;
        const panel = $('quotaPanel');
        if (panel) panel.classList.remove('hidden');
        setBar('quotaDocsBar',    'quotaDocsLabel',    q.documents.used,     q.documents.limit);
        setBar('quotaVectorsBar', 'quotaVectorsLabel', q.vectors.used,       q.vectors.limit);
        setBar('quotaChatBar',    'quotaChatLabel',    q.chat_requests.used, q.chat_requests.limit);

        const uploadBlocked = q.documents.remaining <= 0 || q.vectors.remaining <= 0;
        const chatBlocked   = q.chat_requests.remaining <= 0;

        const setDisabled = (id, disabled, title) => {
            const el = $(id);
            if (!el) return;
            el.disabled = disabled;
            el.classList.toggle('opacity-50', disabled);
            el.classList.toggle('cursor-not-allowed', disabled);
            if (title) el.title = disabled ? title : '';
        };

        setDisabled('pdfUploadButton', uploadBlocked, 'Upload limit reached');
        setDisabled('wikiSubmitButton', uploadBlocked, 'Upload limit reached');
        setDisabled('wikipediaUrl',     uploadBlocked, 'Upload limit reached');
        setDisabled('sendButton',       chatBlocked,   'Chat limit reached');
        setDisabled('messageInput',     chatBlocked,   'Chat limit reached');

        const warn = $('quotaWarning');
        if (warn) {
            const messages = [];
            if (q.documents.remaining <= 0) messages.push('Document limit reached.');
            if (q.vectors.remaining   <= 0) messages.push('Vector storage cap reached.');
            if (q.chat_requests.remaining <= 0) messages.push('Chat message limit reached — clear conversation to reset.');
            warn.textContent = messages.join(' ');
            warn.classList.toggle('hidden', messages.length === 0);
        }
    }

    async function refreshQuota() {
        try {
            const { ok, data } = await apiJson('/api/quota');
            if (ok) applyQuota(data);
        } catch (_) { /* ignore */ }
    }

    async function checkHealth() {
        const status = $('connectionStatus');
        try {
            const { ok, data } = await apiJson('/api/health');
            if (ok && data.status === 'healthy') {
                status.innerHTML = '<span class="w-2 h-2 bg-green-500 rounded-full mr-2"></span><span class="text-gray-600">Connected</span>';
            } else {
                status.innerHTML = '<span class="w-2 h-2 bg-red-500 rounded-full mr-2"></span><span class="text-gray-600">Connection error</span>';
            }
        } catch (_) {
            status.innerHTML = '<span class="w-2 h-2 bg-red-500 rounded-full mr-2"></span><span class="text-gray-600">Offline</span>';
        }
    }

    async function loadDocuments() {
        try {
            const { ok, data } = await apiJson('/api/documents');
            if (!ok) return;
            const list = $('documentsList');
            if (!data.documents || data.documents.length === 0) {
                list.innerHTML = '<p class="text-sm text-gray-500">No documents loaded yet.</p>';
                return;
            }
            list.innerHTML = '';
            data.documents.forEach((doc) => {
                const row = document.createElement('div');
                row.className = 'flex items-center justify-between p-2 bg-gray-50 rounded border text-xs';
                const icon = doc.type === 'pdf' ? 'fa-file-pdf text-red-500' : 'fa-globe text-blue-500';
                row.innerHTML = `
                    <div class="flex items-center flex-1 min-w-0">
                        <i class="fas ${icon} mr-2"></i>
                        <span class="truncate" title="${escapeHtml(doc.original_name)}">${escapeHtml(doc.original_name)}</span>
                    </div>`;
                const removeBtn = document.createElement('button');
                removeBtn.className = 'ml-2 text-gray-400 hover:text-red-500';
                removeBtn.innerHTML = '<i class="fas fa-times"></i>';
                removeBtn.addEventListener('click', () => removeDocument(doc.id));
                row.appendChild(removeBtn);
                list.appendChild(row);
            });
        } catch (err) {
            console.error('loadDocuments error', err);
        }
    }

    async function removeDocument(documentId) {
        const { ok } = await apiJson('/api/remove-document', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ document_id: documentId }),
        });
        if (ok) { showNotification('Document removed', 'success'); loadDocuments(); refreshQuota(); }
        else    { showNotification('Failed to remove document', 'error'); }
    }

    async function handleFileUpload(event) {
        const file = event.target.files[0];
        if (!file) return;
        if (!file.name.toLowerCase().endsWith('.pdf')) {
            showNotification('Please select a PDF file', 'error');
            return;
        }
        const formData = new FormData();
        formData.append('file', file);
        showLoading();
        try {
            const res = await fetch('/api/upload-pdf', { method: 'POST', body: formData });
            const data = await res.json().catch(() => ({}));
            if (data && data.quota) applyQuota(data.quota);
            if (res.ok) {
                showNotification(`PDF processed (${data.document_info?.chunks_count ?? '?'} chunks)`, 'success');
                addMessageToChat('system', `✅ Loaded "${file.name}" (${data.document_info?.chunks_count ?? '?'} sections). Ask away!`);
                loadDocuments();
                refreshQuota();
            } else {
                showNotification(data.error || 'Failed to upload PDF', 'error');
            }
        } catch (err) {
            console.error(err);
            showNotification('Network error while uploading', 'error');
        } finally {
            hideLoading();
            event.target.value = '';
        }
    }

    async function processWikipediaUrl() {
        const url = $('wikipediaUrl').value.trim();
        if (!url) { showNotification('Please enter a Wikipedia URL', 'error'); return; }
        showLoading();
        try {
            const { ok, data } = await apiJson('/api/process-url', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ url }),
            });
            if (ok) {
                showNotification(`Loaded "${data.document_info?.original_name ?? 'article'}"`, 'success');
                addMessageToChat('system', `✅ Loaded "${data.document_info?.original_name}" (${data.document_info?.chunks_count ?? '?'} sections).`);
                $('wikipediaUrl').value = '';
                loadDocuments();
                refreshQuota();
            } else {
                showNotification(data.error || 'Failed to process Wikipedia URL', 'error');
            }
        } catch (err) {
            console.error(err);
            showNotification('Network error while processing URL', 'error');
        } finally {
            hideLoading();
        }
    }

    async function sendMessage() {
        const input = $('messageInput');
        const message = input.value.trim();
        if (!message || state.isProcessing) return;
        input.value = '';
        state.isProcessing = true;

        addMessageToChat('user', message);
        const typingId = addTypingIndicator();
        try {
            const { ok, data } = await apiJson('/api/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message }),
            });
            removeTypingIndicator(typingId);
            if (ok) {
                addMessageToChat('ai', data.response, {
                    sources: data.sources,
                    contextual_links: data.contextual_links,
                    followup_questions: data.followup_questions,
                    relevant_docs_count: data.relevant_docs_count,
                    context_used: data.context_used,
                });
            } else {
                addMessageToChat('ai', data.response || data.error || 'Sorry, I hit an error. Please try again.');
            }
        } catch (err) {
            removeTypingIndicator(typingId);
            console.error(err);
            addMessageToChat('ai', 'Network error — please try again in a moment.');
        } finally {
            state.isProcessing = false;
        }
    }

    function avatarHtml(sender) {
        if (sender === 'user') {
            return '<div class="flex-shrink-0 w-8 h-8 bg-gray-600 rounded-full flex items-center justify-center"><i class="fas fa-user text-white text-sm"></i></div>';
        }
        if (sender === 'system') {
            return '<div class="flex-shrink-0 w-8 h-8 bg-green-600 rounded-full flex items-center justify-center"><i class="fas fa-info text-white text-sm"></i></div>';
        }
        return '<div class="flex-shrink-0 w-8 h-8 bg-blue-600 rounded-full flex items-center justify-center"><i class="fas fa-robot text-white text-sm"></i></div>';
    }

    function buildMetaSection(metadata) {
        let html = '';
        if (metadata.sources && metadata.sources.length) {
            html += `
                <div class="mt-3 pt-3 border-t border-gray-200">
                    <div class="text-xs text-gray-500 mb-1">Sources</div>
                    <div class="flex flex-wrap gap-1">
                        ${metadata.sources.map(s => `<span class="px-2 py-1 bg-blue-100 text-blue-800 rounded text-xs">${escapeHtml(s)}</span>`).join('')}
                    </div>
                </div>`;
        }
        if (metadata.contextual_links && metadata.contextual_links.length) {
            html += `
                <div class="mt-3 pt-3 border-t border-gray-200">
                    <div class="text-xs text-gray-600 mb-2 flex items-center"><i class="fas fa-external-link-alt mr-1"></i> Explore further</div>
                    <div class="space-y-2">
                        ${metadata.contextual_links.map(link => `
                            <a href="${escapeHtml(link.url)}" target="_blank" rel="noopener noreferrer"
                               class="block p-2 bg-gray-50 rounded hover:bg-gray-100 link-card border">
                                <div class="text-sm font-medium text-blue-600 hover:text-blue-800">${escapeHtml(link.title)}</div>
                                <div class="text-xs text-gray-500 mt-1">${escapeHtml(link.description)}</div>
                                <div class="text-xs text-gray-400 mt-1">${escapeHtml(link.source)}</div>
                            </a>`).join('')}
                    </div>
                </div>`;
        }
        if (metadata.followup_questions && metadata.followup_questions.length) {
            html += '<div class="mt-3 pt-3 border-t border-gray-200"><div class="text-xs text-gray-600 mb-2">You might also ask</div><div class="space-y-1" data-followups></div></div>';
        }
        if (metadata.context_used) {
            html += `
                <div class="mt-2 pt-2 border-t border-gray-100">
                    <div class="text-xs text-gray-400 flex items-center">
                        <i class="fas fa-database mr-1"></i>
                        Grounded in ${Number(metadata.relevant_docs_count) || 0} retrieved document section(s)
                    </div>
                </div>`;
        }
        return html;
    }

    function addMessageToChat(sender, message, metadata) {
        const wrapper = document.createElement('div');
        wrapper.className = 'chat-message flex items-start space-x-3';

        const bubbleClasses = sender === 'user'
            ? 'flex-1 bg-gray-100 rounded-lg p-4 shadow-sm'
            : 'flex-1 bg-white rounded-lg p-4 shadow-sm border border-gray-200';

        wrapper.innerHTML = `
            ${avatarHtml(sender)}
            <div class="${bubbleClasses}">
                <div class="message-content">${formatMessage(message)}</div>
                ${sender === 'ai' && metadata ? buildMetaSection(metadata) : ''}
            </div>`;

        // Wire follow-up question buttons after insertion
        if (sender === 'ai' && metadata && metadata.followup_questions) {
            const host = wrapper.querySelector('[data-followups]');
            if (host) {
                metadata.followup_questions.forEach((question) => {
                    const btn = document.createElement('button');
                    btn.className = 'block w-full text-left p-2 text-sm text-gray-700 hover:bg-gray-50 rounded border border-gray-200 hover:border-blue-300 transition-colors';
                    btn.textContent = question;
                    btn.addEventListener('click', () => {
                        $('messageInput').value = question;
                        sendMessage();
                    });
                    host.appendChild(btn);
                });
            }
        }

        $('chatMessages').appendChild(wrapper);
        scrollToBottom();
    }

    function addTypingIndicator() {
        const id = 'typing-' + Date.now();
        const wrapper = document.createElement('div');
        wrapper.id = id;
        wrapper.className = 'chat-message flex items-start space-x-3';
        wrapper.innerHTML = `
            ${avatarHtml('ai')}
            <div class="flex-1 bg-white rounded-lg p-4 shadow-sm border border-gray-200">
                <div class="typing-indicator text-gray-500">
                    <i class="fas fa-circle text-xs"></i>
                    <i class="fas fa-circle text-xs mx-1"></i>
                    <i class="fas fa-circle text-xs"></i>
                    <span class="ml-2">Thinking…</span>
                </div>
            </div>`;
        $('chatMessages').appendChild(wrapper);
        scrollToBottom();
        return id;
    }

    function removeTypingIndicator(id) {
        const el = document.getElementById(id);
        if (el) el.remove();
    }

    async function clearConversation() {
        if (!confirm('Clear conversation history?')) return;
        const { ok } = await apiJson('/api/clear-conversation', { method: 'POST' });
        if (ok) {
            $('chatMessages').innerHTML = `
                <div class="chat-message flex items-start space-x-3">
                    ${avatarHtml('ai')}
                    <div class="flex-1 bg-white rounded-lg p-4 shadow-sm border border-gray-200">
                        <div class="message-content"><p>Conversation cleared. Ask me anything about your loaded documents.</p></div>
                    </div>
                </div>`;
            showNotification('Conversation cleared', 'success');
            refreshQuota();
        } else {
            showNotification('Failed to clear conversation', 'error');
        }
    }

    // ---- Wire-up ------------------------------------------------------------
    document.addEventListener('DOMContentLoaded', () => {
        checkHealth();
        loadDocuments();
        refreshQuota();

        $('pdfUpload').addEventListener('change', handleFileUpload);
        $('pdfUploadButton').addEventListener('click', () => $('pdfUpload').click());
        $('wikiSubmitButton').addEventListener('click', processWikipediaUrl);
        $('wikipediaUrl').addEventListener('keypress', (e) => { if (e.key === 'Enter') processWikipediaUrl(); });
        $('sendButton').addEventListener('click', sendMessage);
        $('messageInput').addEventListener('keypress', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
        });
        $('clearConversationButton').addEventListener('click', clearConversation);
        $('healthCheckButton').addEventListener('click', checkHealth);
        $('sidebarToggleButton').addEventListener('click', () => $('sidebar').classList.toggle('open'));
    });
})();
