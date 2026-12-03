import { initFloorOutline } from "./floor-outline.js";
import { selectZone, updateZoneShape } from "./zones.js";

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

function makeId(prefix) {
    return prefix + Array.from(crypto.getRandomValues(new Uint32Array(4)),
        value => value.toString(16).padStart(8, "0")).join("");
}

export function initMapEditor(svg, showZones, initialLayout) {
    const edit = document.getElementById("edit-map");
    const save = document.getElementById("save-map");
    const cancel = document.getElementById("cancel-map");
    const add = document.getElementById("add-map-table");
    const remove = document.getElementById("delete-map-table");
    const status = document.getElementById("map-edit-status");
    const details = document.getElementById("map-table-editor");
    const sidebar = document.getElementById("sidebar-content");
    const name = document.getElementById("map-table-name");
    const binding = document.getElementById("map-table-binding");
    const floorSelect = document.getElementById("map-floor");
    const addFloor = document.getElementById("add-map-floor");
    const editOutline = document.getElementById("edit-floor-outline");
    const outlinePanel = document.getElementById("floor-outline-editor");
    let savedLayout = initialLayout;
    let activeFloorId = initialLayout.floors[0].id;
    let draftFloors = [];
    let editingOutline = false;
    let draggingOutline = false;
    let layout = null;
    let draft = [];
    let selected = null;
    let drag = null;
    let saving = false;

    const showOutline = initFloorOutline(svg, () => {
        floorSelect.selectedOptions[0].textContent = currentFloor().name;
        updateControls();
    }, dragging => {
        draggingOutline = dragging;
        updateControls();
    });

    function currentFloor() {
        const floors = layout ? draftFloors : savedLayout.floors;
        return floors.find(floor => floor.id === activeFloorId) ?? floors[0];
    }

    function showFloorOptions() {
        const floors = layout ? draftFloors : savedLayout.floors;
        activeFloorId = currentFloor().id;
        floorSelect.replaceChildren(...floors.map(floor => new Option(floor.name, floor.id)));
        floorSelect.value = activeFloorId;
    }

    function revealSidebar() {
        if (document.getElementById("app").classList.contains("sidebar-collapsed")) {
            document.getElementById("sidebar-toggle").click();
        }
    }

    function pointOnMap(event) {
        return new DOMPoint(event.clientX, event.clientY)
            .matrixTransform(svg.getScreenCTM().inverse());
    }

    function updateControls() {
        const busy = saving || drag !== null || draggingOutline;
        const scanner = layout?.bindings.find(item => item.zone_id === selected?.id);
        save.disabled = busy || draft.some(zone => !zone.name.trim())
            || draftFloors.some(floor => !floor.name.trim())
            || (JSON.stringify(draft) === JSON.stringify(layout?.zones)
                && JSON.stringify(draftFloors) === JSON.stringify(layout?.floors));
        add.disabled = cancel.disabled = name.disabled = busy;
        addFloor.disabled = editOutline.disabled = floorSelect.disabled = busy;
        outlinePanel.inert = saving;
        svg.classList.toggle("saving-map", saving);
        remove.disabled = busy || Boolean(scanner);
        binding.textContent = scanner
            ? `Сканер: ${scanner.scanner_id}. Отвяжите его перед удалением стола.`
            : "Сканер не назначен.";
    }

    function choose(zone) {
        selected = zone;
        details.hidden = !zone;
        name.value = zone?.name ?? "";
        if (zone) {
            selectZone(svg, zone);
            revealSidebar();
        }
        updateControls();
    }

    function renderFloor(zone = null) {
        const source = layout ? draft : savedLayout.zones;
        const zones = source.filter(item => item.floor_id === activeFloorId);
        showZones(zones, layout ? choose : undefined);
        if (layout) {
            choose(zone);
        }
        showOutline(currentFloor(), editingOutline);
    }

    function closeEditor(nextLayout, message) {
        svg.classList.remove("editing-map", "saving-map");
        savedLayout = nextLayout;
        layout = null;
        draft = [];
        draftFloors = [];
        selected = null;
        editingOutline = false;
        details.hidden = true;
        sidebar.hidden = false;
        add.hidden = addFloor.hidden = editOutline.hidden = save.hidden = cancel.hidden = true;
        edit.hidden = false;
        floorSelect.disabled = false;
        outlinePanel.inert = false;
        showFloorOptions();
        renderFloor();
        status.textContent = message;
    }

    floorSelect.addEventListener("change", () => {
        activeFloorId = floorSelect.value;
        renderFloor();
    });

    addFloor.addEventListener("click", () => {
        const bounds = svg.viewBox.baseVal;
        const left = bounds.x;
        const top = bounds.y;
        const right = left + bounds.width;
        const bottom = top + bounds.height;
        activeFloorId = makeId("floor-");
        draftFloors.push({
            id: activeFloorId,
            name: `Этаж ${draftFloors.length + 1}`,
            outline: [{x: left, y: top}, {x: right, y: top},
                {x: right, y: bottom}, {x: left, y: bottom}],
        });
        showFloorOptions();
        enterOutlineMode(true);
        document.getElementById("floor-name").select();
    });

    function enterOutlineMode(active) {
        editingOutline = active;
        editOutline.textContent = active ? "Готово с контуром" : "Изменить контур";
        add.hidden = active;
        status.textContent = active
            ? "Перетащите синие углы. Нажмите «Сохранить», чтобы применить изменения."
            : "Выберите стол, чтобы изменить его название или размер.";
        renderFloor();
        if (active) {
            revealSidebar();
        }
    }

    editOutline.addEventListener("click", () => enterOutlineMode(!editingOutline));
    showFloorOptions();
    renderFloor();
    floorSelect.disabled = false;

    edit.disabled = false;
    edit.addEventListener("click", async () => {
        edit.disabled = true;
        try {
            const response = await fetch("/api/map/layout", { cache: "no-store" });
            if (!response.ok) {
                throw new Error("Не удалось открыть редактор карты.");
            }
            layout = await response.json();
            draft = structuredClone(layout.zones);
            draftFloors = structuredClone(layout.floors);
            showFloorOptions();
            svg.classList.add("editing-map");
            edit.hidden = sidebar.hidden = true;
            add.hidden = addFloor.hidden = editOutline.hidden = save.hidden = cancel.hidden = false;
            editOutline.textContent = "Изменить контур";
            renderFloor();
            status.textContent = "Выберите стол, чтобы изменить его название или размер.";
        } catch (error) {
            status.textContent = error.message;
        } finally {
            edit.disabled = false;
        }
    });

    add.addEventListener("click", () => {
        const bounds = svg.viewBox.baseVal;
        const width = Math.min(3, bounds.width);
        const height = Math.min(2, bounds.height);
        const zone = {
            id: makeId("zone-"),
            floor_id: activeFloorId,
            name: "Новый стол",
            shape: {
                type: "rectangle",
                x: bounds.x + (bounds.width - width) / 2,
                y: bounds.y + (bounds.height - height) / 2,
                width,
                height,
            },
        };
        draft.push(zone);
        renderFloor(zone);
        name.focus();
        name.select();
    });

    name.addEventListener("input", () => {
        selected.name = name.value;
        const group = svg.querySelector(`.map-zone[data-zone-id="${CSS.escape(selected.id)}"]`);
        group.querySelector(".zone-label").textContent = selected.name;
        updateControls();
    });

    remove.addEventListener("click", () => {
        draft = draft.filter(zone => zone.id !== selected.id);
        renderFloor();
        status.textContent = "Стол удалён из черновика.";
    });

    cancel.addEventListener("click", () => closeEditor(layout, "Правки отменены."));
    save.addEventListener("click", async () => {
        saving = true;
        updateControls();
        try {
            const response = await fetch("/api/map/layout", {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ revision: layout.revision, zones: draft, floors: draftFloors }),
            });
            if (!response.ok) {
                const error = await response.json().catch(() => null);
                throw new Error(typeof error?.detail === "string"
                    ? error.detail : "Не удалось сохранить карту.");
            }
            const saved = await response.json();
            closeEditor(saved, "Карта сохранена.");
        } catch (error) {
            status.textContent = error.message;
        } finally {
            saving = false;
            if (layout) {
                updateControls();
            }
        }
    });

    svg.addEventListener("pointerdown", event => {
        if (!layout || editingOutline || saving || drag || event.button !== 0) {
            return;
        }
        const group = event.target.closest(".map-zone");
        const zone = group && draft.find(item => item.id === group.dataset.zoneId);
        if (!zone) {
            return;
        }
        choose(zone);
        drag = {
            group,
            zone,
            origin: zone.shape,
            start: pointOnMap(event),
            pointerId: event.pointerId,
            resize: event.target.classList.contains("zone-resize-handle"),
        };
        updateControls();
        group.setPointerCapture(event.pointerId);
    });

    svg.addEventListener("pointermove", event => {
        if (drag?.pointerId !== event.pointerId) {
            return;
        }
        const { group, zone, start, origin, resize } = drag;
        const point = pointOnMap(event);
        const dx = point.x - start.x;
        const dy = point.y - start.y;
        const bounds = svg.viewBox.baseVal;
        const right = bounds.x + bounds.width;
        const bottom = bounds.y + bounds.height;
        if (resize) {
            const maxWidth = right - origin.x;
            const maxHeight = bottom - origin.y;
            zone.shape = {
                ...origin,
                width: clamp(origin.width + dx, Math.min(0.5, maxWidth), maxWidth),
                height: clamp(origin.height + dy, Math.min(0.5, maxHeight), maxHeight),
            };
        } else {
            zone.shape = {
                ...origin,
                x: clamp(origin.x + dx, bounds.x, right - origin.width),
                y: clamp(origin.y + dy, bounds.y, bottom - origin.height),
            };
        }
        updateZoneShape(group, zone.shape);
    });

    function finishDrag(event) {
        if (drag?.pointerId !== event.pointerId) {
            return;
        }
        const { group, zone, origin } = drag;
        drag = null;
        if (event.type !== "pointerup") {
            zone.shape = origin;
            updateZoneShape(group, origin);
        }
        updateControls();
    }

    svg.addEventListener("pointerup", finishDrag);
    svg.addEventListener("pointercancel", finishDrag);
    svg.addEventListener("lostpointercapture", finishDrag);
}
