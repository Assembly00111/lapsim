// Numbers as people read them. Lap times are good to about 0.03 s, differences to about 0.001 s.
const SPACE = "\u00a0"; // keeps a number and its unit on one line
const JOULES_PER_WH = 3600;

const fixed = (value, digits) => value.toFixed(digits).replace("-", "\u2212");
const signed = (value, digits) => {
  const text = fixed(value, digits);
  return Number(value.toFixed(digits)) > 0 ? `+${text}` : text.replace(/^\u2212(0(\.0+)?)$/, "$1");
};
const small = (value) => (Math.abs(value) < 0.1 ? 3 : 2);

export const seconds = (s) => fixed(s, 2) + SPACE + "s";
export const secondsSize = (s) => fixed(Math.abs(s), small(s)) + SPACE + "s";
export const secondsChange = (s) => signed(s, small(s)) + SPACE + "s";
export const secondsFine = (s) => signed(s, 4) + SPACE + "s";

const whDigits = (wh) => (Math.abs(wh) < 10 ? 1 : 0);
export const wattHours = (j) => fixed(j / JOULES_PER_WH, whDigits(j / JOULES_PER_WH)) + SPACE + "Wh";
export const wattHoursChange = (j) => signed(j / JOULES_PER_WH, whDigits(j / JOULES_PER_WH)) + SPACE + "Wh";
export const wattHoursFine = (j) => signed(j / JOULES_PER_WH, 2) + SPACE + "Wh";
export const kilowattHours = (j) => fixed(j / JOULES_PER_WH / 1000, 1) + SPACE + "kWh";
export const kilowattHoursChange = (j) => signed(j / JOULES_PER_WH / 1000, 1) + SPACE + "kWh";

export const kmh = (v) => fixed(v * 3.6, 0) + SPACE + "km/h";
export const kmhFine = (v) => fixed(v * 3.6, 1) + SPACE + "km/h";
export const kmhChange = (v) => signed(v * 3.6, 1) + SPACE + "km/h";
export const metres = (m) => fixed(m, m < 100 ? 1 : 0) + SPACE + "m";
export const kilometres = (m) => String(Number((m / 1000).toFixed(1))) + SPACE + "km";
export const percent = (share, digits = 0) => fixed(100 * share, digits) + "%";
export const share = (value) => (value > 0 && value < 0.005 ? "<1%" : percent(value));
export const percentChange = (share) => signed(100 * share, 1) + "%";
export const withUnit = (value, unit) => (unit === "-" ? String(value) : value + SPACE + unit.replace("^2", "²").replace("^3", "³"));
export const plainUnit = (unit) => (unit === "-" ? "" : unit.replace("^2", "²").replace("^3", "³").replace("*", "·"));
