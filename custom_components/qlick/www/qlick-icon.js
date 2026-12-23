/* Qlick's sidebar icon.
 * Home Assistant draws the sidebar before it opens any panel, so the icon cannot be
 * registered by qlick-panel.js. This small script is added to every page by the
 * integration and registers the icon set "qlick", so the panel can use "qlick:remote".
 * The glyph is one 24x24 path: the remote is solid, the Q and its buttons are cut out.
 *
 * It is registered in both places Home Assistant looks: window.customIcons (what the
 * frontend reads today) and window.customIconsets (the documented form).
 */

const GLYPHS = {
  remote:
    "M9.22 1H14.78A3.03 3.03 0 0 1 17.8 4.03V19.97A3.03 3.03 0 0 1 14.78 23H9.22A3.03 3.03 0 0 1 6.2 19.97V4.03A3.03 3.03 0 0 1 9.22 1ZM10.13 2.77A2.42 2.42 0 0 0 7.71 5.19V8.92A2.42 2.42 0 0 0 10.13 11.34L12.44 11.34L12.86 12.33L14.55 12.33L14.15 11.34H13.87A2.42 2.42 0 0 0 16.29 8.92V5.19A2.42 2.42 0 0 0 13.87 2.77ZM10.39 4.43H13.61A1.01 1.01 0 0 1 14.62 5.44V8.67A1.01 1.01 0 0 1 13.61 9.68H13.47L12.86 8.17L11.09 8.17L11.73 9.68H10.39A1.01 1.01 0 0 1 9.38 8.67V5.44A1.01 1.01 0 0 1 10.39 4.43ZM10.03 15.48A1.31 1.31 0 1 0 7.41 15.48A1.31 1.31 0 1 0 10.03 15.48ZM13.31 15.48A1.31 1.31 0 1 0 10.69 15.48A1.31 1.31 0 1 0 13.31 15.48ZM16.59 15.48A1.31 1.31 0 1 0 13.97 15.48A1.31 1.31 0 1 0 16.59 15.48ZM8.27 19.27H8.27A0.76 0.76 0 0 0 7.51 20.02V20.28A0.76 0.76 0 0 0 8.27 21.03H15.73A0.76 0.76 0 0 0 16.49 20.28V20.02A0.76 0.76 0 0 0 15.73 19.27Z",
};

async function getIcon(name) {
  return { path: GLYPHS[name] || "" };
}

window.customIcons = window.customIcons || {};
window.customIcons.qlick = {
  getIcon,
  getIconList: async () => Object.keys(GLYPHS).map((name) => ({ name })),
};
window.customIconsets = window.customIconsets || {};
window.customIconsets.qlick = getIcon;
