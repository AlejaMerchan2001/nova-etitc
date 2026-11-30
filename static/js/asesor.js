const codigo = document.body.dataset.codigo;
const registro = document.getElementById("logAsesor");
const formulario = document.getElementById("formAsesor");
const campoTexto = document.getElementById("textoAsesor");
const mensajeError = document.getElementById("errorAsesor");
const etiquetaEstado = document.getElementById("estadoChat");
const botonCerrar = document.getElementById("cerrarChat");
const CLASES_ESTADO = { "En espera": "espera", "En atención": "atencion", "Cerrada": "cerrada" };

let ultimoId = 0;
let consultando = false;

const escaparHtml = (texto) => String(texto).replace(/[&<>"]/g, (caracter) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[caracter]));

async function llamarApi(url, opciones = {}) {
  const respuesta = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opciones });
  if (respuesta.status === 401) location.href = "/admin/login";
  const datos = await respuesta.json();
  if (!respuesta.ok) throw new Error(datos.error || "Error de conexión con el servidor.");
  return datos;
}

function pintarEstado(estado) {
  etiquetaEstado.textContent = estado;
  etiquetaEstado.className = `estado ${CLASES_ESTADO[estado] || ""}`;
  const cerrada = estado === "Cerrada";
  document.querySelector(".chatAsesor").classList.toggle("cerrada", cerrada);
  botonCerrar.disabled = cerrada;
}

function pintarMensajes(mensajes) {
  mensajes.forEach((mensaje) => {
    const burbuja = document.createElement("div");
    burbuja.className = `msg ${mensaje.autor}`;
    burbuja.innerHTML = mensaje.autor === "sistema"
      ? escaparHtml(mensaje.texto)
      : `${escaparHtml(mensaje.texto)}<time>${mensaje.enviado_en}</time>`;
    registro.appendChild(burbuja);
    ultimoId = Math.max(ultimoId, mensaje.id);
  });
  if (mensajes.length) registro.scrollTop = registro.scrollHeight;
}

async function actualizar() {
  if (consultando) return;
  consultando = true;
  try {
    const datos = await llamarApi(`/api/admin/conversacion/${encodeURIComponent(codigo)}?desde=${ultimoId}`);
    pintarMensajes(datos.mensajes);
    pintarEstado(datos.estado);
  } catch (error) {
    mensajeError.textContent = error.message;
  } finally {
    consultando = false;
  }
}

async function enviar(texto) {
  mensajeError.textContent = "";
  try {
    await llamarApi(`/api/admin/conversacion/${encodeURIComponent(codigo)}/mensajes`, {
      method: "POST",
      body: JSON.stringify({ texto }),
    });
    await actualizar();
  } catch (error) {
    mensajeError.textContent = error.message;
  }
}

formulario.addEventListener("submit", (evento) => {
  evento.preventDefault();
  const texto = campoTexto.value.trim();
  if (!texto) return;
  campoTexto.value = "";
  enviar(texto);
});

document.querySelectorAll("#rapidas button").forEach((boton) => {
  boton.addEventListener("click", () => enviar(boton.textContent));
});

botonCerrar.addEventListener("click", async () => {
  try {
    await llamarApi(`/api/admin/conversacion/${encodeURIComponent(codigo)}/cerrar`, { method: "POST" });
    await actualizar();
  } catch (error) {
    mensajeError.textContent = error.message;
  }
});

actualizar();
setInterval(actualizar, 3000);
