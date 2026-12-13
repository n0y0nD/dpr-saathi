// Invented example values. The geometry and the labels both read from here, so they cannot disagree.
export const EX = {
  layers: [ // name, thickness in mm, colour; bottom first
    ['Subgrade', 500, 0x6d5136], ['GSB', 200, 0x9a8f7d], ['WMM', 250, 0x7d8490], ['DBM', 50, 0x3b414c], ['BC', 40, 0x20252e],
  ],
  layer: {name: 'GSB', schedule: 200, estimate: 150},         // mm
  span: {schedule: [2, 10], estimate: [2, 12]},               // number x metres
  rail: {schedule: 300, estimate: 200},                       // metres
};
export const TOTAL = EX.layers.reduce((s, l) => s + l[1], 0) / 1000; // m
