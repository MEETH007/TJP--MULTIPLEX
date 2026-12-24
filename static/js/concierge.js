function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
}

function setCsrfToken(token) {
    if (!token) return;
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta) meta.setAttribute("content", token);
}

function isAllowedConciergeHref(href) {
    return (
        href.startsWith("/select-seats?") ||
        href === "/bookings" ||
        href === "/scan"
    );
}

function appendSafeReply(container, replyHtml) {
    container.textContent = "";
    const parser = new DOMParser();
    const doc = parser.parseFromString(String(replyHtml || ""), "text/html");

    const walk = (node, target) => {
        node.childNodes.forEach((child) => {
            if (child.nodeType === Node.TEXT_NODE) {
                target.appendChild(document.createTextNode(child.textContent));
            } else if (child.nodeType === Node.ELEMENT_NODE) {
                const tag = child.tagName.toLowerCase();
                if (tag === "br") {
                    target.appendChild(document.createElement("br"));
                } else if (tag === "a") {
                    const href = child.getAttribute("href") || "";
                    if (isAllowedConciergeHref(href)) {
                        const a = document.createElement("a");
                        a.setAttribute("href", href);
                        a.className = "concierge-link";
                        a.textContent = child.textContent;
                        target.appendChild(a);
                    } else {
                        target.appendChild(document.createTextNode(child.textContent));
                    }
                } else {
                    target.appendChild(document.createTextNode(child.textContent));
                }
            }
        });
    };

    walk(doc.body, container);
}

function appendAdminPasswordPrompt(container, messagesBox) {
    const form = document.createElement("form");
    form.className = "concierge-auth-form";
    form.autocomplete = "off";

    const pwInput = document.createElement("input");
    pwInput.type = "password";
    pwInput.placeholder = "Enter admin passcode...";
    pwInput.required = true;
    pwInput.autocomplete = "current-password";
    pwInput.setAttribute("aria-label", "Admin passcode");

    const submitBtn = document.createElement("button");
    submitBtn.type = "submit";
    submitBtn.className = "cinebot-send-btn";
    submitBtn.textContent = "Unlock";

    const statusMsg = document.createElement("div");
    statusMsg.className = "concierge-auth-status";

    form.appendChild(pwInput);
    form.appendChild(submitBtn);
    container.appendChild(form);
    container.appendChild(statusMsg);

    setTimeout(() => pwInput.focus(), 60);

    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const passcode = pwInput.value.trim();
        if (!passcode) return;

        submitBtn.disabled = true;
        submitBtn.textContent = "...";
        statusMsg.textContent = "";
        statusMsg.style.color = "";

        try {
            const res = await fetch("/api/admin-unlock", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": getCsrfToken(),
                },
                body: JSON.stringify({ passcode }),
            });
            const data = await res.json();
            if (data.csrf_token) setCsrfToken(data.csrf_token);

            if (res.ok && data.success) {
                pwInput.value = "";
                form.remove();
                appendSafeReply(
                    container,
                    data.reply || 'Access granted. Opening <a href="/bookings">Admin Ledger →</a>'
                );
                if (data.redirect) {
                    setTimeout(() => {
                        window.location.href = data.redirect;
                    }, 550);
                }
            } else {
                statusMsg.textContent = data.message || "Incorrect admin passcode.";
                statusMsg.style.color = "#f0a193";
                pwInput.value = "";
                submitBtn.disabled = false;
                submitBtn.textContent = "Unlock";
                pwInput.focus();
            }
        } catch (err) {
            statusMsg.textContent = "Could not verify passcode. Please try again.";
            statusMsg.style.color = "#f0a193";
            submitBtn.disabled = false;
            submitBtn.textContent = "Unlock";
        }
        messagesBox.scrollTop = messagesBox.scrollHeight;
    });
}

function toggleAIChat() {
    const box = document.getElementById("cinebot-window");
    if (!box) return;
    const isOpen = box.style.display === "flex";
    box.style.display = isOpen ? "none" : "flex";
    if (!isOpen) {
        const input = document.getElementById("aiInput");
        if (input) setTimeout(() => input.focus(), 80);
    }
}

async function sendAIMessage() {
    const input = document.getElementById("aiInput");
    const messagesBox = document.getElementById("chatMessages");
    if (!input || !messagesBox) return;

    const msg = input.value.trim();
    if (!msg) return;

    const userBubble = document.createElement("div");
    userBubble.className = "cinebot-bubble cinebot-bubble-user";
    userBubble.textContent = msg;
    messagesBox.appendChild(userBubble);

    input.value = "";
    messagesBox.scrollTop = messagesBox.scrollHeight;

    const loadingBubble = document.createElement("div");
    loadingBubble.className = "cinebot-bubble cinebot-bubble-bot";
    loadingBubble.style.fontStyle = "italic";
    loadingBubble.style.color = "#8b857b";
    loadingBubble.textContent = "Checking theater inventory...";
    messagesBox.appendChild(loadingBubble);
    messagesBox.scrollTop = messagesBox.scrollHeight;

    try {
        const res = await fetch("/api/ai-concierge", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": getCsrfToken(),
            },
            body: JSON.stringify({ message: msg }),
        });
        const data = await res.json();
        if (data.csrf_token) setCsrfToken(data.csrf_token);
        loadingBubble.style.fontStyle = "normal";
        loadingBubble.style.color = "";
        appendSafeReply(
            loadingBubble,
            data.reply || "I am ready to help with tickets and showtimes!"
        );
        if (data.action === "prompt_admin_password") {
            appendAdminPasswordPrompt(loadingBubble, messagesBox);
        } else if (data.redirect) {
            setTimeout(() => {
                window.location.href = data.redirect;
            }, 550);
        }
    } catch (e) {
        loadingBubble.style.fontStyle = "normal";
        loadingBubble.style.color = "#f0a193";
        loadingBubble.textContent = "Could not reach concierge. Please try again.";
    }
    messagesBox.scrollTop = messagesBox.scrollHeight;
}
