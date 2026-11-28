document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("form[data-confirm]").forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (!window.confirm(form.dataset.confirm)) {
                event.preventDefault();
            }
        });
    });

    const chatbot = document.getElementById("chatbot");
    if (chatbot) {
        const toggle = document.getElementById("chatbot-toggle");
        const panel = document.getElementById("chatbot-panel");
        const close = document.getElementById("chatbot-close");
        const form = document.getElementById("chatbot-form");
        const input = document.getElementById("chatbot-input");
        const messages = document.getElementById("chatbot-messages");

        const setOpen = (open) => {
            panel.hidden = !open;
            toggle.setAttribute("aria-expanded", String(open));
            if (open) input.focus();
        };
        toggle.addEventListener("click", () => setOpen(panel.hidden));
        close.addEventListener("click", () => setOpen(false));

        const addMessage = (text, type) => {
            const item = document.createElement("div");
            item.className = `chatbot-message ${type}`;
            item.textContent = text;
            messages.appendChild(item);
            messages.scrollTop = messages.scrollHeight;
        };

        const sendQuestion = async (question) => {
            const message = question.trim();
            if (!message) return;
            addMessage(message, "user");
            input.value = "";
            const typing = document.createElement("div");
            typing.className = "chatbot-message bot chatbot-typing";
            typing.textContent = "Đang trả lời...";
            messages.appendChild(typing);

            try {
                const csrfToken = form.querySelector("[name=csrfmiddlewaretoken]").value;
                const response = await fetch(chatbot.dataset.endpoint, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": csrfToken,
                    },
                    body: JSON.stringify({ message }),
                });
                const data = await response.json();
                typing.remove();
                if (!response.ok) throw new Error(data.reply || "Không thể kết nối trợ lý.");
                addMessage(data.reply, "bot");
            } catch (error) {
                typing.remove();
                addMessage(error.message || "Có lỗi xảy ra. Vui lòng thử lại.", "bot");
            }
        };

        form.addEventListener("submit", (event) => {
            event.preventDefault();
            sendQuestion(input.value);
        });
        document.querySelectorAll(".chatbot-suggestions button").forEach((button) => {
            button.addEventListener("click", () => sendQuestion(button.dataset.question));
        });
    }
});
