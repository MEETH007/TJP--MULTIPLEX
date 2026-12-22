function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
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
                    if (href.startsWith("/select-seats?")) {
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
    loadingBubble.style.color = "#94a3b8";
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
        loadingBubble.style.fontStyle = "normal";
        loadingBubble.style.color = "#cbd5e1";
        appendSafeReply(
            loadingBubble,
            data.reply || "I am ready to help with tickets and showtimes!"
        );
    } catch (e) {
        loadingBubble.style.fontStyle = "normal";
        loadingBubble.style.color = "#ef4444";
        loadingBubble.textContent = "Could not reach concierge. Please try again.";
    }
    messagesBox.scrollTop = messagesBox.scrollHeight;
}
