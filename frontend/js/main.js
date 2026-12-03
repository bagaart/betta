import {
    getMap,
    getMapSvg,
    getLayout,
    getPositioningMode,
    setPositioningMode
} from "./api.js";

import {
    loadMap,
    initMapControls,
    initMapDragging
} from "./map.js";

import {
    renderZones,
    clearZoneSelection
} from "./zones.js";

import {
    updateSidebar,
    clearZoneSidebar
} from "./sidebar.js";

import {
    connectTags,
    clearTagSelection,
    selectTagById
} from "./tags.js";
import { initMapEditor } from "./map-editor.js";


// Управление боковой панелью
function initSidebarToggle() {
    const app = document.getElementById("app");
    const toggleButton = document.getElementById("sidebar-toggle");

    if (!app || !toggleButton) {
        console.error("Не найдены элементы боковой панели");
        return;
    }

    toggleButton.addEventListener("click", () => {
        const isCollapsed = app.classList.toggle("sidebar-collapsed");

        toggleButton.title = isCollapsed
            ? "Показать панель"
            : "Скрыть панель";

        toggleButton.textContent = isCollapsed ? "›" : "‹";
    });
}

let selectedZone = null;
let latestTags = [];
let selectedTagId = null;


/**
 * Обновляет содержимое боковой панели.
 */
function refreshSidebar() {
    if (document.querySelector(".editing-map")) {
        return;
    }
    updateSidebar({
        zone: selectedZone,
        tags: latestTags,
        selectedId: selectedTagId,
        onTagSelected: tag => {
            selectTagById(tag.tag_id);
        }
    });
}

async function initPositioningMode() {
    const select = document.getElementById("positioning-mode");
    const status = document.getElementById("positioning-status");

    if (!select || !status) {
        console.error("Не найден переключатель режима позиционирования");
        return;
    }

    try {
        const data = await getPositioningMode();

        select.value = data.mode;

        select.addEventListener("change", async () => {
            const selectedMode = select.value;

            select.disabled = true;
            status.textContent = "Сохранение...";

            try {
                const result = await setPositioningMode(selectedMode);

                select.value = result.mode;
                status.textContent = "Режим изменён";

                console.log("Режим позиционирования:", result.mode);

            } catch (error) {
                console.error("Ошибка переключения режима:", error);

                status.textContent = "Ошибка переключения";

                // Возвращаем фактический режим backend.
                try {
                    const current = await getPositioningMode();
                    select.value = current.mode;
                } catch (refreshError) {
                    console.error(
                        "Не удалось получить текущий режим:",
                        refreshError
                    );
                }

            } finally {
                select.disabled = false;
            }
        });

    } catch (error) {
        console.error("Ошибка загрузки режима:", error);
        status.textContent = "Не удалось загрузить режим";
        select.disabled = true;
    }
}


// Инициализация приложения
async function init() {
    initSidebarToggle();

    try {

        await initPositioningMode();

        const mapContainer = document.getElementById("map");

        if (!mapContainer) {
            throw new Error("Элемент #map не найден");
        }

        // Загружаем данные карты и зоны
        const [mapData, layout] = await Promise.all([
            getMap(),
            getLayout()
        ]);

        // Загружаем SVG
        const svgText = await getMapSvg(mapData.file);

        const svg = await loadMap(
            mapContainer,
            svgText
        );

        initToolbarToggle();

        // Подключаем масштабирование
        initMapControls();
        // Подключаем перемещение карты
        initMapDragging();


        // Отображаем зоны
        function showZones(currentZones, onZoneSelected) {
            selectedZone = null;
            clearTagSelection();
            clearZoneSidebar();
            renderZones(svg, currentZones, zone => {
                if (onZoneSelected) {
                    onZoneSelected(zone);
                    return;
                }
                selectedZone = zone;
                refreshSidebar();
            });
        }

        initMapEditor(svg, showZones, layout);

        // Подключаем получение меток
        connectTags(
            svg,

            // Метка выбрана на карте.
            tag => {
                selectedTagId = tag.tag_id;
                refreshSidebar();

                console.log("Выбрана метка:", tag);
            },

            // Получен новый список меток от backend.
            (tags, selectedId) => {
                latestTags = tags;
                selectedTagId = selectedId;
                refreshSidebar();
            }
        );


        const mapViewport = document.querySelector(".map-viewport");

        mapViewport.addEventListener("click", event => {
            if (!svg.classList.contains("editing-map") && !event.target.closest(".map-zone")) {
                clearZoneSelection(svg);

                selectedZone = null;

                clearTagSelection();
                clearZoneSidebar();
            }
        });

        console.log("Карта и зоны успешно загружены");

    } catch (error) {
        console.error("Ошибка инициализации приложения:", error);

        const mapContainer = document.getElementById("map");

        if (mapContainer) {
            mapContainer.innerHTML = `
                <div style="
                    padding: 20px;
                    color: #c62828;
                    background: #ffebee;
                    border: 1px solid #ef9a9a;
                ">
                    Не удалось загрузить карту или зоны
                </div>
            `;
        }
    }
}

function initToolbarToggle() {
    const toolbar = document.querySelector(".map-toolbar");
    const toggle = document.getElementById("toolbar-toggle");

    if (!toolbar || !toggle) {
        return;
    }

    toggle.addEventListener("click", () => {
        const collapsed = toolbar.classList.toggle("collapsed");

        toggle.textContent = collapsed ? "☰" : "×";
        toggle.title = collapsed
            ? "Показать панель управления"
            : "Скрыть панель управления";
        toggle.setAttribute(
            "aria-label",
            toggle.title
        );
    });
}


document.addEventListener("DOMContentLoaded", init);
