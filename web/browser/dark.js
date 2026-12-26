(on) => {
  // Scurisce i siti chiari: inverte la pagina e rimette a posto foto e video. Quelli già scuri restano come sono.
  const KEY = '__jarvisDark', root = document.documentElement;
  if (window[KEY]) { document.adoptedStyleSheets = document.adoptedStyleSheets.filter((s) => s !== window[KEY]); window[KEY] = null; }
  if (!on || !document.body || !/^https?:/.test(location.protocol)) return;
  const light = (e) => {
    const c = getComputedStyle(e).backgroundColor.match(/[\d.]+/g)?.map(Number) || [0, 0, 0, 0];
    return c.length > 3 && c[3] < .5 ? null : (c[0] * .3 + c[1] * .59 + c[2] * .11) / 255;
  };
  const text = getComputedStyle(document.body).color.match(/[\d.]+/g).map(Number);
  const back = light(document.body) ?? light(root) ?? ((text[0] + text[1] + text[2]) / 765 > .6 ? 0 : 1);
  if (back < .45) return;
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(`html { background-color: #fff !important; filter: invert(.91) hue-rotate(180deg) !important; }
    img, video, picture > img, canvas, embed, object, iframe, svg image, [style*="background-image"], [style*="background: url"] { filter: invert(1) hue-rotate(180deg) !important; }
    [style*="background-image"] :is(img, video) { filter: none !important; }
    :fullscreen, :fullscreen :is(video, img, canvas) { filter: none !important; }`);
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet]; window[KEY] = sheet;
}
