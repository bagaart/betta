export function initMapEditor(svg, showZones) {
    const edit = document.getElementById("edit-map");
    const save = document.getElementById("save-map");
    const cancel = document.getElementById("cancel-map");
    const status = document.getElementById("map-edit-status");
    let layout = null;
    let positions = new Map();
    let drag = null;

    function pointOnMap(event) {
        return new DOMPoint(event.clientX, event.clientY)
            .matrixTransform(svg.getScreenCTM().inverse());
    }

    function closeEditor(zones, message) {
        svg.classList.remove("editing-map");
        layout = null;
        positions.clear();
        save.hidden = cancel.hidden = true;
        edit.hidden = false;
        showZones(zones);
        status.textContent = message;
    }

    edit.disabled = false;
    edit.addEventListener("click", async () => {
        edit.disabled = true;
        try {
            const response = await fetch("/api/map/layout", { cache: "no-store" });
            if (!response.ok) {
                throw new Error("Не удалось открыть редактор карты.");
            }
            layout = await response.json();
            showZones(layout.zones);
            svg.classList.add("editing-map");
            edit.hidden = true;
            save.hidden = cancel.hidden = false;
            save.disabled = true;
            status.textContent = "Перетащите стол на новое место.";
        } catch (error) {
            status.textContent = error.message;
        } finally {
            edit.disabled = false;
        }
    });

    cancel.addEventListener("click", () => closeEditor(layout.zones, "Правки отменены."));
    save.addEventListener("click", async () => {
        save.disabled = cancel.disabled = true;
        try {
            const response = await fetch("/api/map/layout", {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    revision: layout.revision,
                    positions: Object.fromEntries(positions),
                }),
            });
            if (!response.ok) {
                const error = await response.json().catch(() => null);
                throw new Error(typeof error?.detail === "string"
                    ? error.detail : "Не удалось сохранить карту.");
            }
            const zones = layout.zones.map(zone => ({
                ...zone,
                shape: { ...zone.shape, ...positions.get(zone.id) },
            }));
            closeEditor(zones, "Карта сохранена.");
        } catch (error) {
            status.textContent = error.message;
        } finally {
            save.disabled = positions.size === 0;
            cancel.disabled = false;
        }
    });

    function drawPosition(group, shape, { x, y }) {
        const rectangle = group.querySelector(".zone-rectangle");
        const label = group.querySelector(".zone-label");
        rectangle.setAttribute("x", x);
        rectangle.setAttribute("y", y);
        label.setAttribute("x", x + shape.width / 2);
        label.setAttribute("y", y + shape.height / 2);
    }

    svg.addEventListener("pointerdown", event => {
        if (!layout || cancel.disabled || drag || event.button !== 0) {
            return;
        }
        const group = event.target.closest(".map-zone");
        const zone = group && layout.zones.find(item => item.id === group.dataset.zoneId);
        if (!zone) {
            return;
        }
        const start = pointOnMap(event);
        const origin = positions.get(zone.id) ?? zone.shape;
        drag = { group, zone, start, origin, point: origin, pointerId: event.pointerId };
        save.disabled = cancel.disabled = true;
        group.setPointerCapture(event.pointerId);
    });

    svg.addEventListener("pointermove", event => {
        if (drag?.pointerId !== event.pointerId) {
            return;
        }
        const { group, zone, start, origin } = drag;
        const point = pointOnMap(event);
        const bounds = svg.viewBox.baseVal;
        drag.point = {
            x: Math.max(bounds.x, Math.min(
                bounds.x + bounds.width - zone.shape.width, origin.x + point.x - start.x
            )),
            y: Math.max(bounds.y, Math.min(
                bounds.y + bounds.height - zone.shape.height, origin.y + point.y - start.y
            )),
        };
        drawPosition(group, zone.shape, drag.point);
    });

    function finishDrag(event) {
        if (drag?.pointerId !== event.pointerId) {
            return;
        }
        const { group, zone, origin, point } = drag;
        drag = null;
        if (event.type === "pointerup") {
            if (point.x === zone.shape.x && point.y === zone.shape.y) {
                positions.delete(zone.id);
            } else {
                positions.set(zone.id, { x: point.x, y: point.y });
            }
        } else {
            drawPosition(group, zone.shape, origin);
        }
        save.disabled = positions.size === 0;
        cancel.disabled = false;
    }

    svg.addEventListener("pointerup", finishDrag);
    svg.addEventListener("pointercancel", finishDrag);
    svg.addEventListener("lostpointercapture", finishDrag);
}
