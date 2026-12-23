/** The page warms up with the spice level. Colours live in globals.css under [data-heat]. */
export const HEAT = [
  { word: "शांत", say: "Shaant", size: 1 },
  { word: "हल्का", say: "Halka", size: 1 },
  { word: "चटपटा", say: "Chatpata", size: 0.84 },
  { word: "मसाला", say: "Masala", size: 0.9 },
  { word: "तीखा", say: "Teekha", size: 1 },
  { word: "आग!", say: "Aag!", size: 1.3 },
] as const;
