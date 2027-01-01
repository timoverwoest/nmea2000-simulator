// The shape of the yacht as the page shows it: the lines of the sketch, and the tables as
// text. This needs no page, so that the tests can use it.
const heightAt = (rows, place) => {
  const next = rows.findIndex(([along]) => along >= place);
  if (next < 1) return rows.at(next)[1];
  const [[from, low], [to, high]] = [rows[next - 1], rows[next]];
  return low + ((high - low) * (place - from)) / (to - from);
};

// The lines of the side view and the plan, in percents of the length of the hull.
export const outlines = ({ design, shape }) => {
  const draft = (design.draft / design.length) * 100;
  const wide = (design.beam / design.length) * 100;
  const deck = (along) => heightAt(shape.sheer, along);
  const last = 100 - Math.max(shape.transom, 0);
  const end = 100 + Math.min(shape.transom, 0);
  const hull = [
    ...shape.stem
      .filter(([height]) => height <= deck(0))
      .map(([height, along]) => [along, -height])
      .toReversed(),
    ...shape.bottom
      .filter(([along]) => along < end)
      .map(([along, height]) => [along, -height]),
    [end, -heightAt(shape.bottom, end)],
    [last, -deck(last)],
    ...shape.sheer
      .filter(([along]) => along < last)
      .map(([along, height]) => [along, -height])
      .toReversed(),
  ];
  // It begins inside the hull, which is drawn over it.
  const foil = (table) => {
    const rows = [[0, ...table[0].slice(1)], ...table];
    const edge = (at) => rows.map((row) => [row[at], (row[0] / 100) * draft]);
    return [...edge(1), ...edge(2).toReversed()];
  };
  const cabin = [
    ...shape.cabin.map(([along, height]) => [along, -deck(along) - height]),
    ...shape.cabin.map(([along]) => [along, -deck(along)]).toReversed(),
  ];
  const top = Math.min(
    -36,
    -shape.boom_height - 5,
    ...[...hull, ...cabin].map(([, y]) => y - 5)
  );
  const half = shape.deck.map(([along, width]) => [
    along,
    (width / 200) * wide,
  ]);
  const plan = [...half, ...half.map(([along, y]) => [along, -y]).toReversed()];
  return {
    hull,
    keel: foil(shape.keel),
    rudder: foil(shape.rudder),
    cabin,
    plan,
    mast: [deck(shape.mast), top],
    draft,
    wide,
  };
};

// One row per line, as people write it: also with a comma in the number.
export const parse = (text) =>
  text
    .split("\n")
    .map((line) => line.trim().replace(/[\s;]*;$/, ""))
    .filter(Boolean)
    .map((line) =>
      line
        .split(/\s*;\s*|\s+/)
        .map((value) => (value === "" ? NaN : Number(value.replace(",", "."))))
    );

// What the server would refuse: the text about it with its values, or nothing.
export const findProblem = (rows, { columns, least, most, span }) => {
  if (
    rows.length < least ||
    rows.length > most ||
    rows.some(
      (row) => row.length !== columns.length || !row.every(Number.isFinite)
    )
  ) {
    return ["shape_rows", { columns: columns.length, least, most }];
  }
  for (const [index, values] of rows.entries()) {
    const row = index + 1;
    for (const [at, [low, high]] of columns.entries()) {
      const value = values[at];
      if (value < low || value > high) {
        return ["shape_outside", { row, value, low, high }];
      }
    }
    if (index > 0 && values[0] <= rows[index - 1][0]) {
      return ["shape_order", { row }];
    }
    if (span !== null && values[span] >= values[span + 1]) {
      return ["shape_ends", { row }];
    }
  }
  return null;
};
