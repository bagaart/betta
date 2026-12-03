const SVG_NS = "http://www.w3.org/2000/svg";

export function initFloorOutline(svg, onChange, onDrag) {
    const panel = document.getElementById("floor-outline-editor");
    const floorName = document.getElementById("floor-name");
    const add = document.getElementById("add-floor-corner");
    const remove = document.getElementById("delete-floor-corner");
    const layer = document.createElementNS(SVG_NS, "g");
    const polygon = document.createElementNS(SVG_NS, "polygon");
    polygon.classList.add("floor-outline");
    layer.append(polygon);
    svg.prepend(layer);
    const handlesLayer = document.createElementNS(SVG_NS, "g");
    let floor;
    let editing = false;
    let selected = 0;
    let handles = [];
    let drag = null;

    function redraw() {
        polygon.setAttribute("points", floor.outline.map(({ x, y }) => `${x},${y}`).join(" "));
        handles.forEach((handle, index) => {
            handle.setAttribute("cx", floor.outline[index].x);
            handle.setAttribute("cy", floor.outline[index].y);
            handle.classList.toggle("selected", index === selected);
        });
        add.disabled = floor.outline.length >= 100 || drag !== null;
        remove.disabled = floor.outline.length <= 3 || drag !== null;
    }

    function drawHandles() {
        handles.forEach(handle => handle.remove());
        handles = editing ? floor.outline.map((_, index) => {
            const handle = document.createElementNS(SVG_NS, "circle");
            handle.classList.add("floor-vertex");
            handle.setAttribute("r", "0.15");
            handle.dataset.index = index;
            handlesLayer.append(handle);
            return handle;
        }) : [];
        redraw();
    }

    floorName.addEventListener("input", () => {
        floor.name = floorName.value;
        onChange();
    });
    add.addEventListener("click", () => {
        const a = floor.outline[selected];
        const b = floor.outline[(selected + 1) % floor.outline.length];
        floor.outline.splice(selected + 1, 0, { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
        selected++;
        drawHandles();
        onChange();
    });
    remove.addEventListener("click", () => {
        floor.outline.splice(selected, 1);
        selected = Math.min(selected, floor.outline.length - 1);
        drawHandles();
        onChange();
    });

    handlesLayer.addEventListener("pointerdown", event => {
        const handle = event.target.closest(".floor-vertex");
        if (!handle || drag || event.button !== 0) {
            return;
        }
        selected = Number(handle.dataset.index);
        const start = new DOMPoint(event.clientX, event.clientY)
            .matrixTransform(svg.getScreenCTM().inverse());
        drag = { id: event.pointerId, origin: floor.outline[selected], start };
        handle.setPointerCapture(event.pointerId);
        floorName.disabled = true;
        onDrag(true);
        redraw();
    });
    handlesLayer.addEventListener("pointermove", event => {
        if (drag?.id !== event.pointerId) {
            return;
        }
        const { x, y } = new DOMPoint(event.clientX, event.clientY)
            .matrixTransform(svg.getScreenCTM().inverse());
        const bounds = svg.viewBox.baseVal;
        floor.outline[selected] = {
            x: Math.max(bounds.x, Math.min(bounds.x + bounds.width, drag.origin.x + (x - drag.start.x))),
            y: Math.max(bounds.y, Math.min(bounds.y + bounds.height, drag.origin.y + (y - drag.start.y))),
        };
        redraw();
    });
    function finish(event) {
        if (drag?.id !== event.pointerId) {
            return;
        }
        if (event.type !== "pointerup") {
            floor.outline[selected] = drag.origin;
        }
        drag = null;
        floorName.disabled = false;
        redraw();
        onDrag(false);
    }
    handlesLayer.addEventListener("pointerup", finish);
    handlesLayer.addEventListener("pointercancel", finish);
    handlesLayer.addEventListener("lostpointercapture", finish);

    return function showOutline(nextFloor, editMode) {
        if (nextFloor !== floor) {
            selected = 0;
        }
        floor = nextFloor;
        editing = editMode;
        panel.hidden = !editing;
        svg.append(handlesLayer);
        svg.classList.toggle("editing-outline", editing);
        floorName.value = floor.name;
        drawHandles();
    };
}
