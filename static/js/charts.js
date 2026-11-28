(() => {
    const colors = ["#f49a34", "#459af0", "#44c879", "#9a63db", "#e95d67", "#1db4b0", "#e7c443", "#82909a"];
    const readData = (id) => {
        const element = document.getElementById(id);
        return element ? JSON.parse(element.textContent) : null;
    };

    function setupCanvas(canvas) {
        const bounds = canvas.getBoundingClientRect();
        const ratio = window.devicePixelRatio || 1;
        canvas.width = Math.max(1, Math.round(bounds.width * ratio));
        canvas.height = Math.max(1, Math.round(bounds.height * ratio));
        const context = canvas.getContext("2d");
        context.scale(ratio, ratio);
        return { context, width: bounds.width, height: bounds.height };
    }

    function drawBarChart() {
        const canvas = document.getElementById("cashflow-chart");
        const data = readData("cashflow-data");
        if (!canvas || !data || !data.labels.length) return;
        const { context: ctx, width, height } = setupCanvas(canvas);
        const tooltip = document.getElementById("cashflow-tooltip");
        const padding = { top: 12, right: 12, bottom: 30, left: 48 };
        const plotWidth = width - padding.left - padding.right;
        const plotHeight = height - padding.top - padding.bottom;
        const maximum = Math.max(1, ...data.income, ...data.expense) * 1.15;
        const y = (value) => padding.top + plotHeight - value / maximum * plotHeight;
        const groupWidth = plotWidth / data.labels.length;
        const barWidth = Math.min(18, groupWidth * 0.28);
        const barGap = Math.min(5, groupWidth * 0.08);
        const baseline = padding.top + plotHeight;

        ctx.clearRect(0, 0, width, height);
        ctx.font = "10px DM Sans, sans-serif";
        ctx.textBaseline = "middle";
        for (let tick = 0; tick <= 4; tick += 1) {
            const value = maximum * tick / 4;
            const lineY = y(value);
            ctx.strokeStyle = "#e9edf4";
            ctx.setLineDash([4, 5]);
            ctx.beginPath();
            ctx.moveTo(padding.left, lineY);
            ctx.lineTo(width - padding.right, lineY);
            ctx.stroke();
            ctx.setLineDash([]);
            ctx.fillStyle = "#899690";
            ctx.textAlign = "right";
            ctx.fillText(value >= 1000000 ? `${(value / 1000000).toFixed(1)}M` : `${Math.round(value / 1000)}K`, padding.left - 8, lineY);
        }

        const drawBar = (x, value, color) => {
            if (value <= 0) return;
            const barHeight = Math.max(2, baseline - y(value));
            const top = baseline - barHeight;
            const radius = Math.min(barWidth / 2, 7, barHeight / 2);
            ctx.beginPath();
            ctx.moveTo(x, baseline);
            ctx.lineTo(x, top + radius);
            ctx.quadraticCurveTo(x, top, x + radius, top);
            ctx.lineTo(x + barWidth - radius, top);
            ctx.quadraticCurveTo(x + barWidth, top, x + barWidth, top + radius);
            ctx.lineTo(x + barWidth, baseline);
            ctx.closePath();
            ctx.fillStyle = color;
            ctx.fill();
        };

        data.labels.forEach((_, index) => {
            const center = padding.left + groupWidth * (index + 0.5);
            drawBar(center - barWidth - barGap / 2, data.income[index], "#6e83e8");
            drawBar(center + barGap / 2, data.expense[index], "#bdcaf2");
        });

        const labelCount = Math.min(7, data.labels.length);
        ctx.fillStyle = "#778780";
        ctx.textAlign = "center";
        ctx.textBaseline = "top";
        for (let index = 0; index < labelCount; index += 1) {
            const dataIndex = Math.round(index * (data.labels.length - 1) / Math.max(1, labelCount - 1));
            const labelX = padding.left + groupWidth * (dataIndex + 0.5);
            ctx.fillText(data.labels[dataIndex], labelX, baseline + 9);
        }

        if (!tooltip) return;
        const labelElement = tooltip.querySelector("[data-tooltip-label]");
        const incomeElement = tooltip.querySelector("[data-tooltip-income]");
        const expenseElement = tooltip.querySelector("[data-tooltip-expense]");
        const formatMoney = (value) => `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 }).format(value)} ₫`;
        const showTooltip = (index, clientX, clientY) => {
            if (index < 0 || index >= data.labels.length) return;
            labelElement.textContent = data.labels[index];
            incomeElement.textContent = `Thu: ${formatMoney(data.income[index])}`;
            expenseElement.textContent = `Chi: ${formatMoney(data.expense[index])}`;
            tooltip.hidden = false;
            const wrapperRect = canvas.parentElement.getBoundingClientRect();
            const tooltipX = Math.min(
                Math.max(8, clientX - wrapperRect.left + 10),
                wrapperRect.width - tooltip.offsetWidth - 8,
            );
            const tooltipY = Math.max(8, clientY - wrapperRect.top - tooltip.offsetHeight - 10);
            tooltip.style.left = `${tooltipX}px`;
            tooltip.style.top = `${tooltipY}px`;
        };
        const indexAtPointer = (event) => {
            const canvasRect = canvas.getBoundingClientRect();
            const chartX = event.clientX - canvasRect.left;
            if (chartX < padding.left || chartX > width - padding.right) return -1;
            return Math.min(data.labels.length - 1, Math.floor((chartX - padding.left) / groupWidth));
        };

        canvas.onpointermove = (event) => {
            if (event.pointerType === "mouse") {
                showTooltip(indexAtPointer(event), event.clientX, event.clientY);
            }
        };
        canvas.onpointerleave = (event) => {
            if (event.pointerType === "mouse") tooltip.hidden = true;
        };
        canvas.onclick = (event) => {
            showTooltip(indexAtPointer(event), event.clientX, event.clientY);
        };
        canvas.onkeydown = (event) => {
            if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
            event.preventDefault();
            const selectedIndex = Number(canvas.dataset.selectedIndex || 0);
            const nextIndex = Math.max(
                0,
                Math.min(data.labels.length - 1, selectedIndex + (event.key === "ArrowRight" ? 1 : -1)),
            );
            canvas.dataset.selectedIndex = String(nextIndex);
            const centerX = canvas.getBoundingClientRect().left + padding.left + groupWidth * (nextIndex + 0.5);
            const centerY = canvas.getBoundingClientRect().top + padding.top + plotHeight / 2;
            showTooltip(nextIndex, centerX, centerY);
        };
        canvas.tabIndex = 0;
    }

    function drawCategoryChart() {
        const canvas = document.getElementById("category-chart");
        const data = readData("category-data");
        const legend = document.getElementById("category-legend");
        if (!canvas || !data || !data.values.length) return;
        const { context: ctx, width, height } = setupCanvas(canvas);
        const total = data.values.reduce((sum, value) => sum + value, 0);
        const colorsForData = data.colors.map((color, index) => color || colors[index % colors.length]);
        const centerX = width / 2;
        const centerY = height / 2;
        const radius = Math.min(width, height) * 0.45;
        let angle = -Math.PI / 2;
        data.values.forEach((value, index) => {
            const nextAngle = angle + value / total * Math.PI * 2;
            ctx.beginPath();
            ctx.arc(centerX, centerY, radius, angle, nextAngle);
            ctx.arc(centerX, centerY, radius * 0.62, nextAngle, angle, true);
            ctx.closePath();
            ctx.fillStyle = colorsForData[index] || colors[index % colors.length];
            ctx.fill();
            angle = nextAngle;
        });

        if (legend) {
            legend.replaceChildren();
            data.labels.forEach((label, index) => {
                const row = document.createElement("div");
                row.className = "category-legend-row";
                const key = document.createElement("span");
                key.className = "category-legend-key";
                key.style.backgroundColor = colorsForData[index] || colors[index % colors.length];
                const name = document.createElement("span");
                name.className = "category-legend-name";
                name.textContent = label;
                const amount = document.createElement("strong");
                amount.textContent = `${Math.round(data.values[index] / total * 100)}%`;
                row.append(key, name, amount);
                legend.append(row);
            });
        }
    }

    function renderCharts() {
        drawBarChart();
        drawCategoryChart();
    }

    document.addEventListener("DOMContentLoaded", () => {
        renderCharts();
        let resizeTimer;
        window.addEventListener("resize", () => {
            window.clearTimeout(resizeTimer);
            resizeTimer = window.setTimeout(renderCharts, 120);
        });
    });
})();
