export const usd = (x: number | null | undefined) =>
  x == null ? "—" : x.toLocaleString("es-MX", { style: "currency", currency: "USD" });

export const pct = (x: number | null | undefined, d = 2) => (x == null ? "—" : `${(x * 100).toFixed(d)} %`);

export const num = (x: number | null | undefined, d = 4) => (x == null ? "—" : x.toFixed(d));
