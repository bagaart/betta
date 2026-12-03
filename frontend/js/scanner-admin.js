const $ = id => document.getElementById(id);
const list = $("scanner-list");
const empty = $("scanner-empty");
const form = $("scanner-form");
const fields = $("scanner-fields");
const name = $("scanner-name");
const id = $("scanner-id");
const zone = $("scanner-zone");
const x = $("scanner-x");
const y = $("scanner-y");
const range = $("scanner-range");
const add = $("add-scanner");
const reload = $("reload-scanners");
const remove = $("delete-scanner");
const status = $("scanner-status");
let layout = null;
let selectedId = null;
let busy = false;

function report(message, error = false) {
    status.textContent = message;
    status.dataset.error = String(error);
}

function setBusy(next) {
    busy = next;
    fields.disabled = reload.disabled = next;
    add.disabled = next || !layout;
    list.querySelectorAll("button").forEach(button => { button.disabled = next; });
}

function renderList() {
    list.replaceChildren();
    empty.hidden = layout.scanners.length > 0;
    empty.textContent = "Сканеров пока нет.";
    for (const scanner of layout.scanners) {
        const binding = layout.bindings.find(item => item.scanner_id === scanner.id);
        const table = layout.zones.find(item => item.id === binding?.zone_id);
        const floor = layout.floors.find(item => item.id === table?.floor_id);
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.className = "scanner-row";
        button.type = "button";
        button.disabled = busy;
        button.setAttribute("aria-pressed", String(scanner.id === selectedId));
        const identity = document.createElement("span");
        const title = document.createElement("strong");
        const identifier = document.createElement("small");
        const assignment = document.createElement("span");
        assignment.className = "assignment";
        title.textContent = scanner.name;
        identifier.textContent = scanner.id;
        assignment.textContent = table ? `${table.name} · ${floor.name}` : "Без привязки";
        identity.append(title, identifier);
        button.append(identity, assignment);
        button.addEventListener("click", () => openForm(scanner));
        item.append(button);
        list.append(item);
    }
}

function openForm(scanner = null) {
    selectedId = scanner?.id ?? null;
    renderList();
    form.hidden = false;
    $("scanner-placeholder").hidden = true;
    $("details-title").textContent = scanner ? "Настройки сканера" : "Новый сканер";
    name.value = scanner?.name ?? "";
    id.value = scanner?.id ?? "";
    id.readOnly = Boolean(scanner);
    x.value = scanner?.position.x ?? 0;
    y.value = scanner?.position.y ?? 0;
    range.value = scanner?.range ?? 10;
    range.setCustomValidity("");

    const binding = layout.bindings.find(item => item.scanner_id === selectedId);
    const occupied = new Set(layout.bindings.map(item => item.zone_id));
    zone.replaceChildren(new Option("Без привязки", ""));
    for (const floor of layout.floors) {
        const options = document.createElement("optgroup");
        options.label = floor.name;
        for (const table of layout.zones.filter(item => item.floor_id === floor.id)) {
            const unavailable = occupied.has(table.id) && table.id !== binding?.zone_id;
            const option = new Option(unavailable ? `${table.name} (занят)` : table.name, table.id);
            option.disabled = unavailable;
            options.append(option);
        }
        if (options.children.length) {
            zone.append(options);
        }
    }
    zone.value = binding?.zone_id ?? "";
    remove.hidden = !scanner;
    remove.disabled = Boolean(binding);
    $("scanner-delete-hint").hidden = !binding;
    report("");
}

function closeForm() {
    selectedId = null;
    form.hidden = true;
    $("details-title").textContent = "Настройки";
    $("scanner-placeholder").hidden = false;
    renderList();
}

async function load() {
    setBusy(true);
    try {
        const response = await fetch("/api/admin/scanners", { cache: "no-store" });
        if (!response.ok) {
            throw new Error("Не удалось загрузить сканеры.");
        }
        layout = await response.json();
        closeForm();
        report("");
    } catch (error) {
        if (!layout) {
            empty.textContent = "Реестр недоступен.";
        }
        report(error.message, true);
    } finally {
        setBusy(false);
    }
}

async function save(scanners, bindings, message, keepId = null) {
    setBusy(true);
    try {
        const response = await fetch("/api/admin/scanners", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ revision: layout.revision, scanners, bindings }),
        });
        const result = await response.json().catch(() => null);
        if (!response.ok) {
            throw new Error(typeof result?.detail === "string" ? result.detail : "Не удалось сохранить сканеры.");
        }
        layout = result;
        if (keepId) {
            openForm(layout.scanners.find(scanner => scanner.id === keepId));
        } else {
            closeForm();
        }
        report(message);
    } catch (error) {
        report(error.message, true);
    } finally {
        setBusy(false);
    }
}

add.addEventListener("click", () => { openForm(); name.focus(); });
reload.addEventListener("click", load);
$("cancel-scanner").addEventListener("click", () => { closeForm(); report(""); });
range.addEventListener("input", () => range.setCustomValidity(""));

form.addEventListener("submit", event => {
    event.preventDefault();
    if (busy) {
        return;
    }
    const scanner = {
        id: id.value,
        name: name.value.trim(),
        position: { x: x.valueAsNumber, y: y.valueAsNumber },
        range: range.valueAsNumber,
    };
    if (!scanner.name) {
        report("Введите название сканера.", true);
        name.focus();
        return;
    }
    if (scanner.range <= 0) {
        range.setCustomValidity("Введите положительную дальность.");
        range.reportValidity();
        return;
    }
    if (!selectedId && layout.scanners.some(item => item.id === scanner.id)) {
        report("Сканер с таким MQTT ID уже зарегистрирован.", true);
        return;
    }
    const scanners = layout.scanners.filter(item => item.id !== selectedId);
    scanners.push(scanner);
    const bindings = layout.bindings.filter(item => item.scanner_id !== selectedId);
    if (zone.value) {
        bindings.push({ scanner_id: scanner.id, zone_id: zone.value });
    }
    save(scanners, bindings, "Настройки сканера сохранены.", scanner.id);
});

remove.addEventListener("click", () => {
    const scanner = layout.scanners.find(item => item.id === selectedId);
    if (!busy && scanner && window.confirm(`Удалить сканер «${scanner.name}»?`)) {
        save(layout.scanners.filter(item => item.id !== selectedId), layout.bindings, "Сканер удалён.");
    }
});

load();
