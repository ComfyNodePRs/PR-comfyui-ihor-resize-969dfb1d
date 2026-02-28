import { app } from "../../scripts/app.js";

function applyMode(node) {
    const resizeModeWidget = node.widgets?.find(w => w.name === "resize_mode");
    const targetSideWidget = node.widgets?.find(w => w.name === "target_side");
    const widthWidget      = node.widgets?.find(w => w.name === "width");
    const heightWidget     = node.widgets?.find(w => w.name === "height");

    if (!resizeModeWidget) return;

    const isSideMode = resizeModeWidget.value !== "resize";

    // target_side is active only for side modes; width/height only for plain resize.
    if (targetSideWidget) targetSideWidget.disabled = !isSideMode;
    if (widthWidget)      widthWidget.disabled      = isSideMode;
    if (heightWidget)     heightWidget.disabled     = isSideMode;
}

app.registerExtension({
    name: "IhorResize.DynamicWidgets",
    nodeCreated(node) {
        if (node.comfyClass !== "IhorResize") return;

        const resizeModeWidget = node.widgets?.find(w => w.name === "resize_mode");
        if (!resizeModeWidget) return;

        // Apply the correct disabled state immediately on creation.
        applyMode(node);

        // Intercept value changes on resize_mode and re-apply.
        let currentValue = resizeModeWidget.value;
        Object.defineProperty(resizeModeWidget, "value", {
            get() {
                return currentValue;
            },
            set(newVal) {
                currentValue = newVal;
                applyMode(node);
            },
        });
    },
});
