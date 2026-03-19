document.addEventListener("DOMContentLoaded", () => {
    const btn = document.getElementById("findBtn");
    const selects = document.querySelectorAll("select");

    const domainSelect = selects[0];
    const daySelect = selects[1];

    const resultBox = document.getElementById("resultBox");

    btn.addEventListener("click", async () => {
        const domain = domainSelect.value;
        const day = daySelect.value;

        resultBox.innerHTML = "⏳ Finding best slot...";

        try {
            const res = await fetch("/api/find_slots", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                },
                body: JSON.stringify({ group: domain, day: day }),
            });

            const data = await res.json();

            if (!data.best_slot) {
                resultBox.innerHTML = "❌ No slots found.";
                return;
            }

            resultBox.innerHTML = `
                <div style="padding:15px;border-radius:10px;background:#eef;">
                    <h3>✅ Best Slot: ${data.best_slot}</h3>
                    <p><strong>Free Members:</strong> ${data.free_members.join(", ")}</p>
                    <p><strong>Total Free:</strong> ${data.best_count} / ${data.total_members}</p>
                </div>
            `;
        } catch (err) {
            resultBox.innerHTML = "❌ Error occurred.";
        }
    });
});