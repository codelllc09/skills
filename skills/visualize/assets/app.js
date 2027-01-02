/* Opt-in helpers for ordinary DOM controls and a uniformly scaled canvas. */
window.UI = (() => {
  const id = name => document.getElementById(name);
  function live(draw) {
    function refresh(target) {
      for (const el of document.querySelectorAll("output[for],[data-for]")) {
        const x = id(el.dataset.for || el.getAttribute("for"));
        if (x?.type !== "range") continue;
        const digits = Number(el.dataset.digits);
        const s = Number.isInteger(digits) && digits >= 0 && digits <= 20
          ? x.valueAsNumber.toFixed(digits) : x.value;
        if (el.textContent !== s) el.textContent = s;
      }
      draw(target);
    }
    document.addEventListener("input", e => {
      if (!e.target.closest?.(".viz-tweaks-root,.viz-draft")) refresh(e.target);
    });
    document.addEventListener("reset", e => setTimeout(() => refresh(e.target), 0));
    refresh();
    return () => refresh();
  }
  function drag(canvas, move, hit = () => true) {
    let active = null;
    function point(e) {
      const r = canvas.getBoundingClientRect(), css = getComputedStyle(canvas);
      const px = key => parseFloat(css[key]) || 0;
      const left = px("paddingLeft"), top = px("paddingTop");
      const x = (e.clientX - r.left) * canvas.offsetWidth / r.width - canvas.clientLeft - left;
      const y = (e.clientY - r.top) * canvas.offsetHeight / r.height - canvas.clientTop - top;
      return [x * canvas.width / (canvas.clientWidth - left - px("paddingRight")),
              y * canvas.height / (canvas.clientHeight - top - px("paddingBottom"))];
    }
    canvas.style.touchAction = "none";
    canvas.addEventListener("pointerdown", e => {
      if (active !== null || e.button !== 0 || !hit(...point(e), e)) return;
      canvas.setPointerCapture(e.pointerId);
      active = e.pointerId;
    });
    canvas.addEventListener("pointermove", e => {
      if (e.pointerId === active) move(...point(e), e);
    });
    for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) {
      canvas.addEventListener(name, e => { if (e.pointerId === active) active = null; });
    }
  }
  return Object.freeze({id, live, drag});
})();
