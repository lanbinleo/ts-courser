(function() {
    function escapeHtml(value) {
        return value
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function replaceTokens(html, replacements) {
        replacements.forEach(({ token, html: replacement }) => {
            html = html.replace(new RegExp(`<p>${token}</p>`, 'g'), replacement);
            html = html.replace(new RegExp(token, 'g'), replacement);
        });
        return html;
    }

    function resolveTildePath(value, baseUrl) {
        if (!value || value[0] !== '~') {
            return value;
        }
        const resolvedBase = (baseUrl || window.location.origin).replace(/\/$/, '');
        const relativePath = value.slice(1);
        if (!relativePath.startsWith('/')) {
            return `${resolvedBase}/${relativePath}`;
        }
        return `${resolvedBase}${relativePath}`;
    }

    function resolveTildePathsInSource(source, baseUrl) {
        return source.replace(/\((~[^)\s]+)\)/g, (_, path) => `(${resolveTildePath(path, baseUrl)})`);
    }

    function toTildeUrl(value) {
        if (!value) {
            return value;
        }

        if (value.startsWith('~/') || value === '~') {
            return value;
        }

        if (value.startsWith('/')) {
            return `~${value}`;
        }

        try {
            const absolute = new URL(value, window.location.origin);
            return `${'~'}${absolute.pathname}${absolute.search}${absolute.hash}`;
        } catch (error) {
            return value;
        }
    }

    function buildInlineRevealHtml(content, variant, labels) {
        const buttonLabel = variant === 'cloze' ? labels.showBlank : labels.showAnswer;
        const revealLabel = variant === 'cloze' ? labels.blank : labels.answer;
        return `
            <span class="ts-inline-reveal ts-inline-reveal-${variant}">
                <button type="button" class="ts-answer-toggle btn btn-sm btn-outline-primary" aria-expanded="false">
                    ${buttonLabel}
                </button>
                <span class="ts-answer-content d-none">
                    <span class="badge bg-secondary me-2">${revealLabel}</span>${content}
                </span>
            </span>
        `;
    }

    function renderMarkdown(source, options) {
        const labels = {
            answer: options.labels?.answer || 'Answer',
            showAnswer: options.labels?.showAnswer || 'Show Answer',
            hideAnswer: options.labels?.hideAnswer || 'Hide Answer',
            blank: options.labels?.blank || 'Blank',
            showBlank: options.labels?.showBlank || 'Show Blank',
            hideBlank: options.labels?.hideBlank || 'Hide Blank',
        };
        let safeSource = options.sourceIsEscaped ? source : escapeHtml(source);
        safeSource = resolveTildePathsInSource(safeSource, options.baseUrl);
        const replacements = [];
        let inlineIndex = 0;
        let blockIndex = 0;

        safeSource = safeSource.replace(/```answer\s*\n([\s\S]*?)```/gi, (_, content) => {
            const token = `TSNOTE_BLOCK_${blockIndex++}`;
            const innerHtml = renderMarkdown(content.trim(), { ...options, sourceIsEscaped: true });
            replacements.push({
                token,
                html: `
                    <div class="ts-answer-block card border-0 shadow-sm my-3">
                        <div class="card-body">
                            <button type="button" class="ts-answer-toggle btn btn-outline-primary btn-sm" aria-expanded="false">
                                ${labels.showAnswer}
                            </button>
                            <div class="ts-answer-content d-none mt-3">
                                <div class="badge bg-primary mb-2">${labels.answer}</div>
                                <div>${innerHtml}</div>
                            </div>
                        </div>
                    </div>
                `,
            });
            return token;
        });

        safeSource = safeSource.replace(/\/\*([\s\S]+?)\*\//g, (_, content) => {
            const token = `TSNOTE_INLINE_${inlineIndex++}`;
            replacements.push({
                token,
                html: buildInlineRevealHtml(marked.parseInline(content.trim()), 'cloze', labels),
            });
            return token;
        });

        safeSource = safeSource.replace(/~~([\s\S]+?)~~/g, (_, content) => {
            const token = `TSNOTE_INLINE_${inlineIndex++}`;
            replacements.push({
                token,
                html: buildInlineRevealHtml(marked.parseInline(content.trim()), 'answer', labels),
            });
            return token;
        });

        let html = marked.parse(safeSource);
        html = replaceTokens(html, replacements);
        return html;
    }

    function bindRevealToggles(container, labels) {
        container.querySelectorAll('.ts-answer-toggle').forEach((button) => {
            if (button.dataset.bound === 'true') {
                return;
            }
            button.dataset.bound = 'true';
            button.addEventListener('click', () => {
                const content = button.parentElement.querySelector('.ts-answer-content');
                const isHidden = content.classList.contains('d-none');
                const isBlock = button.closest('.ts-answer-block');
                const showText = isBlock ? labels.showAnswer : (button.closest('.ts-inline-reveal-cloze') ? labels.showBlank : labels.showAnswer);
                const hideText = isBlock ? labels.hideAnswer : (button.closest('.ts-inline-reveal-cloze') ? labels.hideBlank : labels.hideAnswer);
                content.classList.toggle('d-none');
                button.setAttribute('aria-expanded', String(isHidden));
                button.textContent = isHidden ? hideText : showText;
            });
        });
    }

    function insertAtCursor(textarea, replacement, replaceFrom, replaceTo) {
        const start = replaceFrom ?? textarea.selectionStart;
        const end = replaceTo ?? textarea.selectionEnd;
        textarea.value = textarea.value.substring(0, start) + replacement + textarea.value.substring(end);
        const nextCursor = start + replacement.length;
        textarea.focus();
        textarea.setSelectionRange(nextCursor, nextCursor);
        textarea.dispatchEvent(new Event('input', { bubbles: true }));
    }

    async function uploadImage(file, options) {
        const formData = new FormData();
        formData.append('file[]', file, file.name || 'clipboard-image.png');

        const response = await fetch(options.uploadUrl, {
            method: 'POST',
            headers: {
                'X-CSRFToken': options.csrfToken,
            },
            body: formData,
        });

        const data = await response.json();
        if (data.code !== 0 || !data.data?.succMap) {
            throw new Error(data.msg || 'Image upload failed');
        }

        return Object.values(data.data.succMap)[0];
    }

    function attachPasteUpload(textarea, options) {
        textarea.addEventListener('paste', async (event) => {
            const items = Array.from(event.clipboardData?.items || []);
            const imageItem = items.find((item) => item.type.startsWith('image/'));
            if (!imageItem) {
                return;
            }
            event.preventDefault();
            const file = imageItem.getAsFile();
            if (!file) {
                return;
            }
            if (file.size > (options.maxSizeBytes || 10 * 1024 * 1024)) {
                alert(options.messages.imageTooLarge);
                return;
            }

            try {
                const imageUrl = await uploadImage(file, options);
                insertAtCursor(textarea, `![Pasted image](${toTildeUrl(imageUrl)})`);
            } catch (error) {
                console.error(error);
                alert(options.messages.uploadFailed);
            }
        });
    }

    function attachMentionMenu(textarea, menu, suggestions, options) {
        let activeItems = [];
        let activeIndex = 0;

        function hideMenu() {
            menu.classList.add('d-none');
            menu.innerHTML = '';
            activeItems = [];
            activeIndex = 0;
        }

        function applySelection(item, range) {
            const markdownLink = `[${item.title}](${item.url})`;
            insertAtCursor(textarea, markdownLink, range.start, range.end);
            hideMenu();
        }

        function renderMenu(items, range) {
            activeItems = items;
            activeIndex = 0;
            menu.innerHTML = items.map((item, index) => `
                <button type="button" class="list-group-item list-group-item-action ${index === 0 ? 'active' : ''}" data-note-index="${index}">
                    <div class="d-flex justify-content-between align-items-center">
                        <span>${item.title}</span>
                        <span class="badge bg-secondary">${item.type}</span>
                    </div>
                    <small class="text-muted">${item.section}</small>
                </button>
            `).join('');
            menu.classList.remove('d-none');

            menu.querySelectorAll('[data-note-index]').forEach((button) => {
                button.addEventListener('click', () => applySelection(items[Number(button.dataset.noteIndex)], range));
            });
        }

        function updateMenu() {
            const caret = textarea.selectionStart;
            const before = textarea.value.slice(0, caret);
            const match = before.match(/@([^\s\]]*)$/);
            if (!match) {
                hideMenu();
                return;
            }

            const query = match[1].toLowerCase();
            const range = { start: caret - match[0].length, end: caret };
            const items = suggestions
                .filter((item) => item.search.includes(query))
                .slice(0, options.maxResults || 8);

            if (!items.length) {
                hideMenu();
                return;
            }
            renderMenu(items, range);
            menu.dataset.rangeStart = String(range.start);
            menu.dataset.rangeEnd = String(range.end);
        }

        textarea.addEventListener('input', updateMenu);
        textarea.addEventListener('click', updateMenu);
        textarea.addEventListener('keydown', (event) => {
            if (menu.classList.contains('d-none') || !activeItems.length) {
                return;
            }
            if (event.key === 'ArrowDown') {
                event.preventDefault();
                activeIndex = (activeIndex + 1) % activeItems.length;
            } else if (event.key === 'ArrowUp') {
                event.preventDefault();
                activeIndex = (activeIndex - 1 + activeItems.length) % activeItems.length;
            } else if (event.key === 'Enter') {
                event.preventDefault();
                applySelection(activeItems[activeIndex], {
                    start: Number(menu.dataset.rangeStart),
                    end: Number(menu.dataset.rangeEnd),
                });
                return;
            } else if (event.key === 'Escape') {
                hideMenu();
                return;
            } else {
                return;
            }

            menu.querySelectorAll('[data-note-index]').forEach((button, index) => {
                button.classList.toggle('active', index === activeIndex);
            });
        });

        document.addEventListener('click', (event) => {
            if (event.target !== textarea && !menu.contains(event.target)) {
                hideMenu();
            }
        });
    }

    window.TSNoteMarkdown = {
        renderMarkdown,
        bindRevealToggles,
        insertAtCursor,
        uploadImage,
        toTildeUrl,
        attachPasteUpload,
        attachMentionMenu,
    };
})();
