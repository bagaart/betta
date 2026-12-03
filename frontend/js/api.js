export async function getMap() {
    const response = await fetch("/api/map");

    if (!response.ok) {
        throw new Error(`Не удалось загрузить карту: ${response.status}`);
    }

    return response.json();
}


export async function getMapSvg(file) {
    const response = await fetch(file, { cache: "no-store" });

    if (!response.ok) {
        throw new Error(`Не удалось загрузить SVG: ${response.status}`);
    }

    return response.text();
}


export async function getLayout() {
    const response = await fetch("/api/map/layout", { cache: "no-store" });

    if (!response.ok) {
        throw new Error(`Не удалось загрузить схему: ${response.status}`);
    }

    return response.json();
}