// La clave de acceso la escribe el usuario en la pantalla de entrada y vive solo en sessionStorage.
// No hay ningún secreto en el código ni en el bundle.
const CLAVE = "bot_clave_sesion";

export const guardarClave = (c: string) => sessionStorage.setItem(CLAVE, c);
export const borrarClave = () => sessionStorage.removeItem(CLAVE);
export const hayClave = () => !!sessionStorage.getItem(CLAVE);

export class ErrorApi extends Error {
  constructor(public estado: number, mensaje: string) {
    super(mensaje);
  }
}

export async function api<T>(ruta: string, metodo: "GET" | "POST" | "PUT" = "GET", cuerpo?: unknown): Promise<T> {
  const r = await fetch(`/api${ruta}`, {
    method: metodo,
    headers: { "X-API-Key": sessionStorage.getItem(CLAVE) ?? "", "Content-Type": "application/json" },
    body: cuerpo ? JSON.stringify(cuerpo) : undefined,
  });
  if (!r.ok) {
    let msg = `Error ${r.status}`;
    try {
      const j = await r.json();
      msg = j.detail ?? j.mensaje ?? msg;
    } catch {
      /* la respuesta no era JSON */
    }
    throw new ErrorApi(r.status, typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json() as Promise<T>;
}
