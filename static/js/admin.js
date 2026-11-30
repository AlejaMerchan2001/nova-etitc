const listaChats = document.getElementById("listaChats");
const CLASES_ESTADO = { "En espera": "espera", "En atención": "atencion", "Cerrada": "cerrada" };

const escaparHtml = (texto) => String(texto ?? "").replace(/[&<>"]/g, (caracter) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[caracter]));

function pintarConversaciones(conversaciones) {
  if (!conversaciones.length) return;
  listaChats.innerHTML = conversaciones.map((conversacion) => `
    <a class="chatFila" href="/admin/conversacion/${encodeURIComponent(conversacion.codigo)}">
      <span class="estado ${CLASES_ESTADO[conversacion.estado] || ""}">${escaparHtml(conversacion.estado)}</span>
      <span class="quien"><b>${escaparHtml(conversacion.estudiante)}</b><small>${escaparHtml(conversacion.tema)} · ${escaparHtml(conversacion.codigo)}</small></span>
      <span class="ultimo">${escaparHtml(conversacion.ultimo_mensaje)}</span>
      <span class="hora">${escaparHtml(conversacion.actualizada)}<small>${conversacion.total_mensajes} mensajes</small></span>
    </a>`).join("");
}

async function actualizarPanel() {
  try {
    const respuesta = await fetch("/api/admin/resumen");
    if (respuesta.status === 401) return location.reload();
    const datos = await respuesta.json();
    Object.entries(datos.resumen).forEach(([clave, valor]) => {
      document.querySelectorAll(`[data-kpi="${clave}"]`).forEach((elemento) => { elemento.textContent = valor; });
    });
    pintarConversaciones(datos.conversaciones);
  } catch {
    /* Sin conexión: se intenta de nuevo en el siguiente ciclo. */
  }
}

document.querySelectorAll(".selectorEstado").forEach((selector) => {
  selector.addEventListener("change", async () => {
    selector.disabled = true;
    const respuesta = await fetch(`/api/admin/solicitud/${selector.dataset.id}/estado`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ estado: selector.value }),
    });
    selector.disabled = false;
    if (respuesta.ok) {
      selector.closest("tr").classList.toggle("resuelta", selector.value === "Resuelta");
      actualizarPanel();
    }
  });
});

setInterval(actualizarPanel, 10000);
