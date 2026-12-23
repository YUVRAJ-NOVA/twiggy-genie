/* These are plain drawing functions, not components. */
/* eslint-disable react/display-name */
import type { ReactNode } from "react";
import { grains, loops, type Rand, seeded } from "./draw";
import { Place, Sprinkle, type Topping } from "./toppings";

type Mix = [of: Topping, count: number, scale?: number, gap?: number, radius?: number];

/* ---------- vessels ---------- */

function Bowl({ id, children }: { id: string; children: ReactNode }) {
  return (
    <>
      <circle cx="50" cy="50" r="48" fill="#dfe5e7" />
      <circle cx="50" cy="50" r="48" fill="none" stroke="#fff" strokeWidth="1.6" strokeDasharray="56 246" transform="rotate(200 50 50)" />
      <circle cx="50" cy="50" r="43.5" fill="#8d9a9f" />
      <clipPath id={id}>
        <circle cx="50.8" cy="51.4" r="41.4" />
      </clipPath>
      <g clipPath={`url(#${id})`}>{children}</g>
    </>
  );
}

function Dish({ children, tint = "#dfe5e7" }: { children: ReactNode; tint?: string }) {
  return (
    <>
      <circle cx="50" cy="50" r="48" fill={tint} />
      <circle cx="50" cy="50" r="39" fill="none" stroke="#a9b5ba" strokeWidth="1.2" />
      <path d="M8 38A44 44 0 0 1 36 8" stroke="#fff" strokeWidth="2.4" fill="none" strokeLinecap="round" />
      {children}
    </>
  );
}

/* ---------- families of food ---------- */

const mix = (rand: Rand, items: Mix[]) =>
  items.map(([of, count, scale, gap, radius], i) => (
    <Sprinkle key={i} rand={rand} of={of} count={count} scale={scale} gap={gap} radius={radius} />
  ));

const curry =
  (sauce: string, light: string, dark: string, items: Mix[], cream = false) =>
  (rand: Rand, id: string) => (
    <Bowl id={id}>
      <circle cx="50" cy="50" r="46" fill={sauce} />
      <path d="M12 60C20 90 74 98 90 58C82 78 40 90 12 60Z" fill={dark} />
      <path d="M18 40C24 18 52 8 72 18C52 16 32 24 18 40Z" fill={light} />
      {mix(rand, items)}
      {cream && (
        <path
          d="M30 52C32 34 60 30 66 46C70 60 48 68 42 56C38 46 54 42 57 50"
          stroke="#fff6e2"
          strokeWidth="3.4"
          fill="none"
          strokeLinecap="round"
        />
      )}
      <Sprinkle rand={rand} of="leaf" count={3} radius={26} gap={18} />
    </Bowl>
  );

const rice =
  (base: string, tones: [string, string, string], items: Mix[], length = 5) =>
  (rand: Rand, id: string) => (
    <Bowl id={id}>
      <circle cx="50" cy="50" r="46" fill={base} />
      {tones.map((tone, i) => (
        <path key={i} d={grains(rand, 95, 42, length)} stroke={tone} strokeWidth="2.1" strokeLinecap="round" fill="none" />
      ))}
      {mix(rand, items)}
    </Bowl>
  );

const tossed =
  (base: string, tones: string[], items: Mix[]) => (rand: Rand, id: string) => (
    <Bowl id={id}>
      <circle cx="50" cy="50" r="46" fill={base} />
      {tones.map((tone, i) => (
        <path key={i} d={grains(rand, 60, 42, 2.4)} stroke={tone} strokeWidth="3.6" strokeLinecap="round" fill="none" />
      ))}
      {mix(rand, items)}
    </Bowl>
  );

const chutney = (x: number, y: number, colour: string, light: string) => (
  <g>
    <circle cx={x} cy={y} r="11" fill="#f4f7f8" />
    <circle cx={x} cy={y} r="9" fill="#8d9a9f" />
    <circle cx={x + 0.4} cy={y + 0.6} r="8.4" fill={colour} />
    <path d={`M${x - 5} ${y - 2}C${x - 3} ${y - 6} ${x + 1} ${y - 6} ${x + 3} ${y - 5}`} stroke={light} strokeWidth="1.6" fill="none" strokeLinecap="round" />
  </g>
);

const dosa = (crisp: string, spots: string) => (rand: Rand) => (
  <Dish>
    <g transform="rotate(-24 50 50)">
      <path d="M2 57C10 46 88 40 99 48C101 60 92 66 50 67C22 68 4 68 2 57Z" fill="#7a4a12" opacity=".3" />
      <path d="M1 52C8 38 88 34 99 42C102 56 92 61 50 62C20 63 2 64 1 52Z" fill={crisp} />
      <path d="M4 50C24 42 78 40 97 45" stroke="#ffe3a1" strokeWidth="3" fill="none" strokeLinecap="round" />
      <path d="M8 57C34 60 76 58 94 53" stroke={spots} strokeWidth="2" fill="none" strokeLinecap="round" />
      <ellipse cx="97" cy="48.5" rx="4" ry="7.4" fill="#f2c14b" />
      <path d={grains(rand, 26, 9, 3)} transform="translate(-4 0) translate(50 50) scale(3.4 .55) translate(-50 -50)" stroke={spots} strokeWidth="1.1" opacity=".55" fill="none" />
    </g>
    {chutney(30, 77, "#f3f6e6", "#fff")}
    {chutney(55, 84, "#d4582a", "#ffb487")}
  </Dish>
);

const pav = (filling: string, items: Mix[]) => (rand: Rand) => (
  <Dish>
    <ellipse cx="53" cy="57" rx="33" ry="29" fill="#5c3410" opacity=".28" />
    <path d="M17 54C14 26 82 22 84 50C86 74 66 80 50 80C32 80 19 74 17 54Z" fill="#e8b468" />
    <path d="M14 53C30 47 68 46 87 51C89 59 80 64 50 65C22 66 12 61 14 53Z" fill={filling} />
    <path d="M17 50C12 20 86 16 84 47C66 42 34 44 17 50Z" fill="#d98a33" />
    <path d="M26 37C32 25 52 21 66 26" stroke="#f9cf8b" strokeWidth="4" fill="none" strokeLinecap="round" />
    <g transform="translate(0 8) translate(50 50) scale(.95 .2) translate(-50 -50)">{mix(rand, items)}</g>
    <Place of="greenChilli" x={77} y={80} a={-30} scale={1.3} />
  </Dish>
);

const flat = (x: number, y: number, r: number, fill: string, spot: string, rand: Rand) => (
  <g>
    <circle cx={x + 1.6} cy={y + 2.6} r={r} fill="#6b3d10" opacity=".3" />
    <circle cx={x} cy={y} r={r} fill={fill} />
    <g transform={`translate(${x} ${y}) scale(${r / 50}) translate(-50 -50)`}>
      <path d={grains(rand, 26, 38, 7)} stroke={spot} strokeWidth="6.5" strokeLinecap="round" fill="none" opacity=".75" />
    </g>
  </g>
);

/* ---------- the menu ---------- */

type Draw = (rand: Rand, id: string) => ReactNode;

const MENU: Record<string, Draw> = {
  "butter-chicken": curry("#ec7a2b", "#f9a455", "#c9541a", [["chicken", 4, 1.1, 21, 24]], true),
  "paneer-butter-masala": curry("#ee6c2f", "#fb9c5a", "#cb481a", [["paneer", 5, 1, 18, 26]], true),
  "kadai-paneer": curry("#c8461c", "#e67438", "#96300f", [["paneer", 4, 1, 20, 25], ["capsicum", 5, 0.95, 12, 32], ["redCapsicum", 3, 0.8, 14, 30]]),
  "chettinad-chicken": curry("#7a2d12", "#a64d22", "#541b09", [["chicken", 4, 1.1, 21, 24], ["dryChilli", 3, 1.1, 18, 28], ["curryLeaf", 4, 0.8, 16, 30]]),
  "rogan-josh": curry("#a82314", "#d1492d", "#7a140b", [["mutton", 4, 1.15, 21, 24]]),
  "prawn-curry": curry("#f0a02c", "#fbc562", "#cf7d14", [["prawn", 5, 1.05, 20, 26], ["curryLeaf", 3, 0.8, 18, 30]]),
  "dal-makhani": curry("#6b2f1c", "#92482c", "#4a1d10", [["mustard", 26, 1.5, 6, 38]], true),
  "kung-pao-chicken": curry("#a33a12", "#cb5e27", "#742408", [["chicken", 5, 0.95, 18, 27], ["peanut", 8, 1, 10, 34], ["dryChilli", 4, 1, 14, 30], ["springOnion", 5, 1, 10, 32]]),
  "veg-manchurian": curry("#5a2410", "#81391b", "#3c1508", [["ball", 6, 1.05, 16, 28], ["springOnion", 10, 1.05, 8, 34]]),
  "chilli-paneer": curry("#b02c12", "#d5512c", "#7e1c09", [["paneer", 5, 0.95, 18, 27], ["capsicum", 4, 0.9, 13, 32], ["onion", 3, 0.8, 16, 30], ["springOnion", 6, 1, 9, 34]]),
  "crab-masala": (rand, id) => (
    <Bowl id={id}>
      <circle cx="50" cy="50" r="46" fill="#a63a12" />
      <path d="M18 40C24 18 52 8 72 18C52 16 32 24 18 40Z" fill="#cd6027" />
      <g fill="none" stroke="#f0562a" strokeWidth="5" strokeLinecap="round">
        <path d="M34 52C20 48 18 40 20 32M66 52C80 48 82 40 80 32M34 60C22 62 18 70 18 76M66 60C78 62 82 70 82 76M38 66C30 74 32 82 34 86M62 66C70 74 68 82 66 86" />
      </g>
      <path d="M14 34C10 22 22 14 28 22L22 28L30 28C28 36 18 40 14 34ZM86 34C90 22 78 14 72 22L78 28L70 28C72 36 82 40 86 34Z" fill="#f0562a" />
      <path d="M28 56C28 40 72 40 72 56C72 72 28 72 28 56Z" fill="#f0562a" />
      <path d="M36 50C42 45 56 45 62 48" stroke="#ff9f75" strokeWidth="3.4" fill="none" strokeLinecap="round" />
      <path d="M43 42V36M57 42V36" stroke="#f0562a" strokeWidth="3" strokeLinecap="round" />
      <circle cx="43" cy="35" r="2.4" fill="#2a0f08" />
      <circle cx="57" cy="35" r="2.4" fill="#2a0f08" />
      <Sprinkle rand={rand} of="leaf" count={5} radius={34} gap={16} />
    </Bowl>
  ),

  "jeera-rice": rice("#f3ead3", ["#fffaf0", "#efe3c4", "#fffdf6"], [["mustard", 22, 1.1, 6, 38], ["leaf", 4, 0.9, 20, 30]]),
  "lemon-rice": rice("#f3c93b", ["#ffe27a", "#f7d250", "#fff0ae"], [["peanut", 7, 1, 13, 34], ["curryLeaf", 5, 0.85, 14, 32], ["mustard", 14, 1.2, 7, 36], ["dryChilli", 2, 1, 24, 24]]),
  "hyderabadi-chicken-biryani": rice("#e7a94a", ["#fff2d6", "#f6c469", "#e8872a"], [["chicken", 3, 1.25, 24, 23], ["onion", 4, 0.75, 16, 32], ["leaf", 5, 1, 15, 32]], 6.4),
  "mutton-biryani": rice("#cf8f3f", ["#fbe6c0", "#e7ab55", "#a85a1f"], [["mutton", 3, 1.25, 24, 23], ["saffron", 7, 1.2, 12, 34], ["leaf", 4, 1, 16, 32]], 6.4),
  "egg-biryani": rice("#ecb653", ["#fff4da", "#f9d07a", "#e9973a"], [["egg", 3, 1.2, 23, 24], ["onion", 3, 0.75, 18, 34], ["leaf", 4, 1, 16, 34]], 6.4),
  "paneer-biryani": rice("#eab04c", ["#fff4dd", "#f7cb74", "#e6893a"], [["paneer", 5, 0.95, 19, 28], ["cashew", 5, 1, 14, 34], ["leaf", 4, 1, 16, 32]], 6.4),
  "veg-dum-biryani": rice("#e3b85a", ["#fff6e0", "#f3cf7e", "#dd9440"], [["peas", 9, 1, 10, 36], ["carrot", 8, 1.1, 11, 34], ["cashew", 4, 1, 16, 32], ["leaf", 4, 1, 16, 30]], 6.4),
  "egg-fried-rice": rice("#e9cf94", ["#fff6de", "#f1dba5", "#d6ac5f"], [["corn", 9, 1.9, 10, 36], ["springOnion", 9, 1.1, 9, 36], ["carrot", 6, 0.9, 12, 34], ["peas", 6, 0.8, 12, 34]]),
  "schezwan-fried-rice": rice("#cf4a1f", ["#f28c5a", "#e2622f", "#b0330f"], [["springOnion", 10, 1.15, 9, 36], ["chilli", 5, 1, 15, 32], ["carrot", 5, 1, 13, 34]]),
  "millet-khichdi": tossed("#dcae4b", ["#edca74", "#c99334", "#f6dc97"], [["peas", 9, 0.9, 10, 36], ["carrot", 7, 1, 12, 34], ["butter", 1, 1.3, 1, 6], ["leaf", 4, 1, 18, 32]]),
  "rava-upma": tossed("#efe2bf", ["#fbf4dd", "#e0cd9a", "#fffaf0"], [["mustard", 16, 1.2, 7, 38], ["cashew", 5, 1.1, 16, 30], ["curryLeaf", 5, 0.85, 15, 32], ["peas", 6, 0.8, 13, 34]]),

  "veg-hakka-noodles": (rand, id) => (
    <Bowl id={id}>
      <circle cx="50" cy="50" r="46" fill="#c4812c" />
      <path d={loops(rand, 11, 42)} stroke="#e2a548" strokeWidth="3.6" fill="none" />
      <path d={loops(rand, 11, 42)} stroke="#f8d282" strokeWidth="3" fill="none" />
      {mix(rand, [["capsicum", 5, 0.8, 17, 32], ["carrot", 9, 1.3, 11, 36], ["springOnion", 8, 1.15, 11, 36], ["redCapsicum", 3, 0.75, 20, 30]])}
    </Bowl>
  ),

  "quinoa-salad": tossed("#e6d5a8", ["#f7ecc9", "#d2b877", "#b5603c"], [["cucumber", 4, 1, 19, 30], ["tomato", 3, 1, 20, 30], ["pomegranate", 12, 1, 7, 38], ["cashew", 4, 0.9, 16, 32], ["leaf", 5, 1.1, 14, 34]]),
  "sprouts-chaat": tossed("#a9bd55", ["#c9d97e", "#7f9a35", "#e4ecb0"], [["chickpea", 6, 0.8, 13, 34], ["pomegranate", 14, 1, 7, 38], ["onion", 4, 0.8, 17, 32], ["tomato", 2, 0.9, 24, 28], ["lemon", 1, 1.3, 1, 12]]),
  "bhel-puri": tossed("#e2b463", ["#fdf0d0", "#f5d693", "#c5662a"], [["tomato", 4, 0.75, 17, 32], ["sev", 22, 1.2, 6, 38], ["pomegranate", 9, 1, 9, 36], ["onion", 3, 0.7, 18, 32], ["leaf", 6, 1, 12, 34]]),
  "paneer-tikka-salad": tossed("#6da23b", ["#86bd4c", "#4f8428", "#a8d46a"], [["cucumber", 5, 1, 16, 33], ["tomato", 3, 0.95, 20, 32], ["onion", 4, 0.9, 16, 32], ["tikka", 5, 0.95, 17, 26]]),
  "grilled-chicken-bowl": tossed("#79ab45", ["#94c65a", "#578b2d", "#b5dc7c"], [["cucumber", 4, 1, 18, 34], ["tomato", 3, 1, 20, 33], ["corn", 10, 1, 7, 38], ["grilled", 3, 1.05, 16, 14]]),

  "masala-dosa": dosa("#eeb443", "#bf7717"),
  "mysore-masala-dosa": dosa("#d9702a", "#8f2e0d"),

  "aloo-paratha": (rand) => (
    <Dish>
      {flat(50, 50, 38, "#eebf6b", "#b8741f", rand)}
      <Place of="butter" x={48} y={46} a={12} scale={1.7} />
      {chutney(82, 76, "#4e8c33", "#a6d47c")}
    </Dish>
  ),
  "chole-bhature": (rand) => (
    <Dish>
      {flat(34, 37, 27, "#f4c56c", "#dd9a3a", rand)}
      <path d="M17 30C22 18 36 13 46 17" stroke="#ffe9b8" strokeWidth="4" fill="none" strokeLinecap="round" />
      <circle cx="66" cy="64" r="28" fill="#f4f7f8" />
      <circle cx="66" cy="64" r="25" fill="#73330f" />
      <g transform="translate(66 64) scale(.62) translate(-50 -50)">{mix(rand, [["chickpea", 16, 1.25, 11, 33], ["leaf", 3, 1.4, 20, 22]])}</g>
      <Place of="onion" x={24} y={74} scale={1.3} />
      <Place of="greenChilli" x={34} y={84} a={-20} scale={1.2} />
    </Dish>
  ),
  "pav-bhaji": (rand) => (
    <Dish>
      <g>
        <rect x="11" y="13" width="46" height="34" rx="11" fill="#5c3410" opacity=".25" />
        <rect x="9" y="10" width="46" height="34" rx="11" fill="#d98a33" />
        <path d="M32 11V43" stroke="#a9601a" strokeWidth="2" />
        <path d="M16 18C20 14 26 14 28 16M38 17C42 14 48 15 50 18" stroke="#f9cf8b" strokeWidth="3" fill="none" strokeLinecap="round" />
      </g>
      <circle cx="62" cy="62" r="29" fill="#f4f7f8" />
      <circle cx="62" cy="62" r="26" fill="#cf4b1c" />
      <path d="M41 56C44 44 58 38 70 42C58 44 48 48 41 56Z" fill="#ea7440" />
      <Place of="butter" x={62} y={60} a={14} scale={1.3} />
      <g transform="translate(62 62) scale(.6) translate(-50 -50)">{mix(rand, [["leaf", 5, 1.3, 20, 34], ["peas", 6, 1, 16, 36]])}</g>
      <Place of="lemon" x={22} y={70} a={-30} scale={1.1} />
    </Dish>
  ),
  "vada-pav": pav("#f0b53a", [["greenChilli", 3, 1.4, 20, 36]]),
  dabeli: pav("#a83a1c", [["pomegranate", 14, 2, 8, 42], ["sev", 14, 1.8, 8, 42]]),

  "idli-sambar": (rand) => (
    <Dish tint="#3f8f4a">
      <path d="M50 4V96M50 26L20 12M50 26L80 12M50 50L8 38M50 50L92 38M50 74L14 72M50 74L86 72" stroke="#6fbb6a" strokeWidth="1.6" />
      {[[30, 36], [66, 28], [30, 68]].map(([x, y], i) => (
        <g key={i}>
          <circle cx={x + 1.6} cy={y + 2.6} r="17" fill="#173d1d" opacity=".4" />
          <circle cx={x} cy={y} r="17" fill="#fffdf6" />
          <path d={`M${x - 10} ${y + 9}A14 14 0 0 0 ${x + 13} ${y + 5}`} stroke="#e4ddc8" strokeWidth="3" fill="none" strokeLinecap="round" />
        </g>
      ))}
      <circle cx="68" cy="67" r="21" fill="#f4f7f8" />
      <circle cx="68" cy="67" r="18.4" fill="#d9731f" />
      <g transform="translate(68 67) scale(.42) translate(-50 -50)">{mix(rand, [["carrot", 5, 1.8, 18, 32], ["curryLeaf", 3, 1.3, 22, 28], ["greenChilli", 2, 1.4, 24, 26]])}</g>
    </Dish>
  ),
  "medu-vada": (rand) => (
    <Dish>
      {[[33, 34], [66, 40], [40, 68]].map(([x, y], i) => (
        <g key={i}>
          <circle cx={x + 1.6} cy={y + 2.6} r="19" fill="#5c3410" opacity=".3" />
          <circle cx={x} cy={y} r="19" fill="#c97a26" />
          <path d={`M${x - 12} ${y - 6}A14 14 0 0 1 ${x + 6} ${y - 13}`} stroke="#f3b962" strokeWidth="3.6" fill="none" strokeLinecap="round" />
          <circle cx={x} cy={y} r="5.6" fill="#7d420d" />
          <circle cx={x + 0.6} cy={y + 1} r="4.4" fill="#dfe5e7" />
          <g transform={`translate(${x} ${y}) scale(.36) translate(-50 -50)`}>
            <path d={grains(rand, 14, 46, 4)} stroke="#96540f" strokeWidth="4" strokeLinecap="round" />
          </g>
        </g>
      ))}
      {chutney(75, 74, "#f3f6e6", "#fff")}
    </Dish>
  ),
  "pani-puri": (rand) => (
    <Dish>
      {[[30, 28], [57, 22], [78, 42], [22, 55], [48, 49], [32, 79]].map(([x, y], i) => (
        <g key={i}>
          <circle cx={x + 1.4} cy={y + 2.2} r="13" fill="#5c3410" opacity=".3" />
          <circle cx={x} cy={y} r="13" fill="#e5a744" />
          <path d={`M${x - 8} ${y - 4}A9 9 0 0 1 ${x + 2} ${y - 9}`} stroke="#ffdf9b" strokeWidth="2.6" fill="none" strokeLinecap="round" />
          <circle cx={x + 1} cy={y + 1} r="6.4" fill="#6f4310" />
          <circle cx={x + 1.4} cy={y + 2} r="5" fill={rand() > 0.5 ? "#5d9a2f" : "#8cba45"} />
        </g>
      ))}
      <circle cx="69" cy="73" r="17" fill="#f4f7f8" />
      <circle cx="69" cy="73" r="14.6" fill="#4f8f2c" />
      <path d="M59 68C62 62 70 60 75 63" stroke="#a9d36e" strokeWidth="2.6" fill="none" strokeLinecap="round" />
      <Place of="leaf" x={71} y={76} scale={1} />
    </Dish>
  ),
  "chicken-kathi-roll": (rand) => (
    <Dish>
      {[0, 1].map((i) => (
        <g key={i} transform={`rotate(-38 50 50) translate(0 ${i * 27 - 13})`}>
          <rect x="7" y="41" width="88" height="24" rx="11" fill="#5c3410" opacity=".28" />
          <rect x="5" y="38" width="88" height="24" rx="11" fill="#f0c274" />
          <path d="M14 45C30 41 60 41 82 44" stroke="#ffe7b6" strokeWidth="3" fill="none" strokeLinecap="round" />
          <path d="M20 55L26 53M40 57L48 55M62 54L68 56" stroke="#b8741f" strokeWidth="3" strokeLinecap="round" />
          <ellipse cx="88" cy="50" rx="7" ry="11.6" fill="#a34a17" />
          <g transform="translate(88 50) scale(.16 .25) translate(-50 -50)">{mix(rand, [["leaf", 3, 3, 24, 26], ["onion", 3, 3, 24, 26]])}</g>
          <path d="M5 50C5 42 8 38 16 38H40V62H16C8 62 5 58 5 50Z" fill="#fffaf0" />
          <path d="M40 38L36 44L40 50L36 56L40 62" stroke="#e2d6bd" strokeWidth="1.6" fill="none" />
          <path d="M12 44H30M12 50H28M12 56H30" stroke="#d7261e" strokeWidth="1.6" />
        </g>
      ))}
    </Dish>
  ),
  "fish-fry": () => (
    <Dish>
      <g transform="rotate(-28 50 50)">
        <path d="M8 55C24 30 60 32 74 50L95 36C92 48 92 58 96 70L74 58C58 78 22 76 8 55Z" fill="#5c2408" opacity=".3" />
        <path d="M6 51C22 26 58 28 72 46L93 32C90 44 90 54 94 66L72 54C56 74 20 72 6 51Z" fill="#dd7a22" />
        <path d="M14 44C26 34 46 32 58 38" stroke="#ffc074" strokeWidth="3.4" fill="none" strokeLinecap="round" />
        <path d="M34 38L30 62M45 36L42 65M56 39L54 62" stroke="#8a3509" strokeWidth="3" strokeLinecap="round" />
        <circle cx="18" cy="48" r="3.2" fill="#fff7e6" />
        <circle cx="18" cy="48" r="1.6" fill="#2a0f08" />
      </g>
      <Place of="lemon" x={74} y={78} a={-20} scale={1.25} />
      <Place of="onion" x={24} y={20} scale={1.4} />
      <Place of="onion" x={33} y={15} scale={1.1} />
      <Place of="leaf" x={57} y={84} a={40} scale={1.4} />
    </Dish>
  ),
  "veg-thali-coastal": (rand) => (
    <Dish>
      {[[50, 21, "#e9a62f", "#ffd274"], [77, 38, "#5d8f34", "#9cc865"], [73, 69, "#fbf3e2", "#fff"], [23, 38, "#b93d17", "#ea7a4d"]].map(([x, y, c, l], i) => (
        <g key={i}>
          <circle cx={x as number} cy={y as number} r="14.6" fill="#f4f7f8" />
          <circle cx={x as number} cy={y as number} r="12.6" fill={c as string} />
          <path d={`M${(x as number) - 8} ${(y as number) - 2}A9 9 0 0 1 ${(x as number) + 3} ${(y as number) - 8}`} stroke={l as string} strokeWidth="2.6" fill="none" strokeLinecap="round" />
        </g>
      ))}
      <g transform="translate(38 68) scale(.46) translate(-50 -50)">
        <circle cx="50" cy="50" r="45" fill="#f3ead3" />
        <path d={grains(rand, 80, 40, 7)} stroke="#fffdf6" strokeWidth="4" strokeLinecap="round" />
        <path d={grains(rand, 40, 40, 7)} stroke="#e4d5ae" strokeWidth="4" strokeLinecap="round" />
      </g>
      <Place of="lemon" x={50} y={44} a={10} scale={0.8} />
    </Dish>
  ),

  "gulab-jamun": (rand, id) => (
    <Bowl id={id}>
      <circle cx="50" cy="50" r="46" fill="#e39a2e" />
      <path d="M18 40C24 18 52 8 72 18C52 16 32 24 18 40Z" fill="#f8c768" />
      {[[36, 38], [64, 40], [50, 65]].map(([x, y], i) => (
        <Place key={i} of="ball" x={x} y={y} scale={1.95} />
      ))}
      {mix(rand, [["pistachio", 11, 1.1, 8, 28], ["saffron", 5, 1.2, 14, 32]])}
    </Bowl>
  ),
  rasmalai: (rand, id) => (
    <Bowl id={id}>
      <circle cx="50" cy="50" r="46" fill="#fbe7a6" />
      <path d="M18 40C24 18 52 8 72 18C52 16 32 24 18 40Z" fill="#fff6d2" />
      {[[37, 38], [64, 44], [46, 67]].map(([x, y], i) => (
        <g key={i}>
          <circle cx={x + 1.4} cy={y + 2.4} r="13.6" fill="#c79a2c" opacity=".45" />
          <circle cx={x} cy={y} r="13.6" fill="#fff3c4" />
          <path d={`M${x - 9} ${y + 5}A10.6 10.6 0 0 0 ${x + 9} ${y + 5}`} stroke="#f0d484" strokeWidth="2.6" fill="none" strokeLinecap="round" />
        </g>
      ))}
      {mix(rand, [["pistachio", 13, 1.15, 8, 32], ["saffron", 9, 1.3, 11, 34]])}
    </Bowl>
  ),
  "fruit-custard": (rand, id) => (
    <Bowl id={id}>
      <circle cx="50" cy="50" r="46" fill="#ffdf7e" />
      <path d="M18 40C24 18 52 8 72 18C52 16 32 24 18 40Z" fill="#fff0b8" />
      {[[34, 36], [66, 62]].map(([x, y], i) => (
        <g key={i} transform={`translate(${x} ${y})`}>
          <circle r="8.6" fill="#78b13f" />
          <circle r="7" fill="#b4da6d" />
          <circle r="2.4" fill="#f5f8dd" />
          <circle r="4.6" fill="none" stroke="#2c3b12" strokeWidth="1.4" strokeDasharray="1 2.6" />
        </g>
      ))}
      {[[62, 34], [38, 64]].map(([x, y], i) => (
        <path key={i} d="M-6-6C0-10 9-4 5 4C2 10-3 9-5 5C-8 0-9-3-6-6Z" transform={`translate(${x} ${y}) rotate(${i * 70})`} fill="#e0333c" />
      ))}
      {mix(rand, [["pomegranate", 14, 1.2, 8, 38], ["leaf", 2, 1.2, 20, 14]])}
    </Bowl>
  ),
  "chocolate-brownie": (rand) => (
    <Dish>
      <path d="M24 32L64 22L82 58L42 74Z" transform="translate(2 8)" fill="#1c0a05" opacity=".35" />
      <path d="M42 66L82 52V62L42 78Z" fill="#31130a" />
      <path d="M22 32L42 66V78L22 44Z" fill="#401a0e" />
      <path d="M22 32L62 20L82 52L42 66Z" fill="#6a3018" />
      <path d="M30 34L60 25" stroke="#9c5734" strokeWidth="3" strokeLinecap="round" />
      <path d="M36 38C44 32 58 30 64 38C72 48 60 54 58 48C56 60 50 60 50 52C46 58 38 52 36 38Z" fill="#fff5e4" />
      <path d="M42 38C48 34 54 34 58 37" stroke="#fff" strokeWidth="3" strokeLinecap="round" fill="none" />
      <path d="M36 44C44 36 52 48 66 38" stroke="#3b1509" strokeWidth="2.6" fill="none" strokeLinecap="round" />
      <g transform="translate(50 48) scale(.5 .4) translate(-50 -50)">{mix(rand, [["pistachio", 5, 2, 18, 40]])}</g>
    </Dish>
  ),
  "peanut-chikki": (rand) => (
    <Dish>
      {[[14, 22, -12], [46, 38, 8]].map(([x, y, a], i) => (
        <g key={i} transform={`rotate(${a} 50 50)`}>
          <rect x={x + 2} y={y + 4} width="42" height="36" rx="4" fill="#5c2f08" opacity=".32" />
          <rect x={x} y={y} width="42" height="36" rx="4" fill="#c8771c" />
          <g transform={`translate(${x + 21} ${y + 18}) scale(.5 .43) translate(-50 -50)`}>
            {mix(rand, [["peanut", 24, 2, 13, 44]])}
          </g>
          <path d={`M${x + 4} ${y + 4}H${x + 22}`} stroke="#ffd48b" strokeWidth="2.2" strokeLinecap="round" />
        </g>
      ))}
    </Dish>
  ),
};

/** For a food we have not drawn yet. */
const plain: Draw = curry("#d98b2b", "#f2b45c", "#b0691a", []);

export const drawnFoods = Object.keys(MENU);

/** `uid` keeps clip paths apart when the same food is on the page twice. */
export function FoodArt({ food, uid }: { food: string; uid: string }) {
  return (
    <svg viewBox="0 0 100 100" aria-hidden="true" className="block size-full overflow-visible">
      {(MENU[food] ?? plain)(seeded(food), `${uid}-${food}`)}
    </svg>
  );
}
