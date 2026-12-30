/** Based on Landwind (MIT, Themesberg). Colours and font: the brand of Tarek Sharbo. */
module.exports = {
  content: ["../docs/index.html"],
  theme: { extend: {
    colors: { sun: { DEFAULT: "#FEC401", dark: "#E5B000", pale: "#FFF6D6" }, app: { DEFAULT: "#1c1c1c", bar: "#2a2a2a", line: "#383838" },
              ink: "#0b0b0b", body: "#444444", volt: "#c9c9c9", amp: "#cf8f72", watt: "#ee5a6d" },
    fontFamily: { sans: ["Poppins", "Segoe UI", "system-ui", "sans-serif"] },
  } },
  plugins: [],
}
