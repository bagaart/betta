export async function getMap() {
    const response = await fetch("/api/map");

    if (!response.ok) {
        throw new Error(`Не удалось загрузить карту: ${response.status}`);
    }

    return response.json();
}


export async function getMapSvg(file) {
    const response = await fetch(file);

    if (!response.ok) {
        throw new Error(`Не удалось загрузить SVG: ${response.status}`);
    }

    return response.text();
}


export async function getZones() {
    const response = await fetch("/api/zones");

    if (!response.ok) {
        throw new Error(`Не удалось загрузить зоны: ${response.status}`);
    }

    return response.json();
}

export async function getPositioningMode() {
    const response = await fetch("/api/positioning/mode");

    if (!response.ok) {
        throw new Error(
            `Не удалось получить режим позиционирования: ${response.status}`
        );
    }

    return response.json();
}


export async function setPositioningMode(mode) {
    const response = await fetch("/api/positioning/mode", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({ mode })
    });

    if (!response.ok) {
        throw new Error(
            `Не удалось изменить режим позиционирования: ${response.status}`
        );
    }

    return response.json();
}