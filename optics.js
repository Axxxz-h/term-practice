// Encode the refraction of a rounded dielectric edge as a two-channel normal
// map. The compositor samples the live backdrop, never the foreground text.
const NS = "http://www.w3.org/2000/svg";
function displacement(width, height, radius) {
    const canvas = document.createElement("canvas");
    const density = Math.min(1, 960 / width, 640 / height);
    const w = canvas.width = Math.round(width * density);
    const h = canvas.height = Math.round(height * density);
    const ctx = canvas.getContext("2d");
    if (!ctx || !w || !h)
        return "";
    const pixels = ctx.createImageData(w, h);
    const r = Math.min(radius, width / 2, height / 2);
    const bevel = Math.min(r, 18);
    for (let y = 0; y < h; y++) {
        for (let x = 0; x < w; x++) {
            const px = (x + .5) * width / w - width / 2;
            const py = (y + .5) * height / h - height / 2;
            const dx = Math.max(0, Math.abs(px) - width / 2 + r);
            const dy = Math.max(0, Math.abs(py) - height / 2 + r);
            const length = Math.hypot(dx, dy);
            const depth = r - length;
            const i = (y * w + x) * 4;
            let shift = 0;
            if (length && depth < bevel) {
                // Snell's law, air to glass (index of refraction 1.5).
                const theta = Math.asin(Math.min(.985, 1 - depth / bevel));
                const bent = theta - Math.asin(Math.sin(theta) / 1.5);
                shift = 124 * Math.tan(bent) / length;
            }
            pixels.data[i] = 128 - Math.sign(px) * dx * shift;
            pixels.data[i + 1] = 128 - Math.sign(py) * dy * shift;
            pixels.data[i + 3] = 255;
        }
    }
    ctx.putImageData(pixels, 0, 0);
    return canvas.toDataURL();
}
export function mountOptics() {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("aria-hidden", "true");
    svg.style.cssText = "position:fixed;width:0;height:0;pointer-events:none";
    document.body.appendChild(svg);
    const tracked = new Map();
    let sequence = 0;
    const resize = new ResizeObserver(entries => {
        for (const entry of entries) {
            const el = entry.target;
            const filter = tracked.get(el);
            if (!filter)
                continue;
            const { offsetWidth: w, offsetHeight: h } = el;
            if (w < 2 || h < 2)
                continue;
            const radius = parseFloat(getComputedStyle(el).borderTopLeftRadius);
            const url = displacement(w, h, radius);
            if (!url)
                continue;
            const map = document.createElementNS(NS, "feImage");
            map.setAttribute("href", url);
            map.setAttribute("preserveAspectRatio", "none");
            map.setAttribute("result", "lens");
            const bend = document.createElementNS(NS, "feDisplacementMap");
            bend.setAttribute("in", "SourceGraphic");
            bend.setAttribute("in2", "lens");
            bend.setAttribute("scale", String(Math.min(42, h * .58)));
            bend.setAttribute("xChannelSelector", "R");
            bend.setAttribute("yChannelSelector", "G");
            filter.replaceChildren(map, bend);
            el.style.setProperty("--lens", "url(#" + filter.id + ")");
        }
    });
    const refresh = () => {
        for (const [el, filter] of tracked) {
            if (!el.isConnected) {
                resize.unobserve(el);
                filter.remove();
                tracked.delete(el);
            }
        }
        document.querySelectorAll(".lens,.mode,.help,.start,.workspace-bar,.tab-lens").forEach(el => {
            if (tracked.has(el))
                return;
            const f = document.createElementNS(NS, "filter");
            f.id = "glass-map-" + ++sequence;
            for (const k of ["x", "y"])
                f.setAttribute(k, "0%");
            for (const k of ["width", "height"])
                f.setAttribute(k, "100%");
            f.setAttribute("color-interpolation-filters", "sRGB");
            svg.appendChild(f);
            tracked.set(el, f);
            resize.observe(el);
        });
    };
    const mutations = new MutationObserver(refresh);
    mutations.observe(document.querySelector(".desk") ?? document.body, { childList: true, subtree: true });
    refresh();
    return () => {
        mutations.disconnect();
        resize.disconnect();
        for (const el of tracked.keys())
            el.style.removeProperty("--lens");
        svg.remove();
    };
}
