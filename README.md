# Bot de reservas para Telegram

[![Pruebas](https://github.com/Chinyiskan/bot-reservas-telegram/actions/workflows/tests.yml/badge.svg)](https://github.com/Chinyiskan/bot-reservas-telegram/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Licencia](https://img.shields.io/badge/licencia-MIT-green)

**Un asistente en Telegram que agenda las citas de tu negocio las 24 horas, sin que tengas que contestar mensajes uno por uno.**
Pensado para barberías, peluquerías, consultorios, centros de estética y cualquier negocio que hoy agenda por WhatsApp o llamadas.

<p align="center">
  <img src="docs/img/demo.gif" alt="Demostración del bot: el cliente reserva una cita en 4 pasos" width="360">
</p>

> Proyecto de demostración con datos de ejemplo (una barbería ficticia, "Barbería Estilo Urbano"). No corresponde a ningún negocio real.

---

## ¿Qué problema resuelve?

Cuando las citas se agendan por mensajes sueltos pasa siempre lo mismo:

- Dos clientes quedan a la misma hora.
- El cliente se olvida de la cita y el espacio se pierde.
- El dueño responde mensajes en vez de trabajar.
- Nadie sabe con certeza qué hay agendado mañana.

Este bot lo resuelve: el cliente elige todo con botones, el sistema solo ofrece horas libres y le recuerda la cita antes de que llegue.

## Cómo funciona para el cliente

| 1. Elige el servicio | 2. Elige el día | 3. Elige la hora |
|:---:|:---:|:---:|
| <img src="docs/img/02-servicio.png" width="260"> | <img src="docs/img/03-dia.png" width="260"> | <img src="docs/img/04-hora.png" width="260"> |

| 4. Confirma sus datos | Recibe su código | Consulta o cancela |
|:---:|:---:|:---:|
| <img src="docs/img/05-confirmar.png" width="260"> | <img src="docs/img/06-cita-confirmada.png" width="260"> | <img src="docs/img/07-mis-citas.png" width="260"> |

Todo se hace con botones, así que el cliente no se equivoca escribiendo fechas u horas. La reserva toma menos de un minuto.

## Qué incluye

- **Reserva guiada en 4 pasos:** servicio, día, hora, y nombre con teléfono. Confirma con un código de reserva.
- **Sin cruces de horario:** calcula las horas libres según lo que dura cada servicio (30 o 60 minutos). Además vuelve a verificar el espacio justo al guardar, así que dos personas no pueden tomar la misma hora aunque pulsen a la vez.
- **Recordatorio automático:** el bot le escribe al cliente antes de su cita (por defecto 2 horas antes, configurable). Si reinicias el bot, los recordatorios pendientes se reprograman solos.
- **Cancelación con un clic:** con `/miscitas` el cliente ve sus reservas y cancela. El espacio queda libre al instante.
- **Panel para el dueño:** `/admin` muestra el resumen de citas y `/exportar` entrega un CSV. Solo funcionan para los administradores que tú definas. Si no configuras ninguno, quedan bloqueados.
- **Aviso al dueño** cada vez que entra una reserva nueva.
- **Google Sheets y Google Calendar (opcional):** si quieres, cada cita se refleja en tu hoja de cálculo o calendario. Necesita tus propias credenciales de Google.
- **Todo configurable:** nombre del negocio, dirección, servicios, precios, horario y zona horaria.

## Para quién es

- **Dueños de negocio:** una forma de dejar de agendar a mano. Se adapta cambiando el catálogo de servicios y el horario.
- **Quien revisa mi trabajo técnico:** un bot de producción pequeño pero completo, con base de datos, tareas programadas, pruebas automáticas y decisiones de seguridad documentadas más abajo.

## Tecnologías

- **Python 3.10+**
- **python-telegram-bot v21** (conversaciones por pasos, botones en línea, tareas programadas)
- **SQLite** (sin servidor, sin configuración)
- **gspread** y **Google Calendar API** (opcionales)
- **unittest** y **GitHub Actions** para las pruebas automáticas

## Cómo probarlo en 5 minutos

**1. Crea tu bot en Telegram.** Habla con [@BotFather](https://t.me/BotFather), envía `/newbot` y copia el token que te entrega. Trátalo como una contraseña: no lo subas a ningún repositorio.

**2. Instala y configura.**

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |    Linux o Mac: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Abre `.env` y pega tu `TELEGRAM_BOT_TOKEN`. Si quieres usar `/admin`, pon también tu ID de Telegram en `ADMIN_CHAT_IDS` (lo ves escribiéndole a @userinfobot).

**3. Ejecútalo.**

```bash
python bot.py
```

Abre tu bot en Telegram y escribe `/start`.

> En Windows también puedes usar un `.bat` que haga estos pasos por ti. Para ver el recordatorio sin esperar, escribe `/demo_recordatorio`: dispara un aviso de prueba en pocos segundos (modo demostración).

### Conectar Google Sheets o Calendar (opcional)

1. En Google Cloud Console crea un proyecto, activa la API de Sheets y/o Calendar y crea una cuenta de servicio. Descarga su JSON como `credentials.json`.
2. Comparte tu hoja o tu calendario con el correo de esa cuenta de servicio, con permiso de editor.
3. Rellena `GOOGLE_SHEET_ID` y/o `GOOGLE_CALENDAR_ID` en `.env` y reinicia el bot.

Esta parte depende de tus credenciales, por eso no viene activada en la demostración.

## Calidad y decisiones de seguridad

Revisé el código buscando fallos reales y dejé esto resuelto y con pruebas:

- **Doble reserva:** la disponibilidad se vuelve a comprobar dentro de la misma transacción que guarda la cita.
- **Permisos de administrador a prueba de olvidos:** si no configuras `ADMIN_CHAT_IDS`, nadie accede a `/admin` ni a `/exportar`. Nunca queda abierto por defecto.
- **Nombres con caracteres raros:** los nombres de clientes se escapan antes de enviarse, para que un nombre con `*` o `_` no rompa los mensajes.
- **Zona horaria del negocio:** fechas y recordatorios usan la zona configurada, no la del servidor.
- **Recordatorios que sobreviven a un reinicio:** se reconstruyen desde la base de datos al iniciar.
- **Google sin bloquear el bot:** las llamadas a Google se hacen fuera del hilo principal, para que un servicio lento no congele las reservas.
- **El token no queda en los logs.**

Ejecutar las 10 pruebas automáticas:

```bash
python -m unittest discover -s tests -v
```

## Límites actuales (honestidad ante todo)

- Está pensado para un solo negocio y una sola agenda, no para varias sedes ni varios barberos.
- SQLite es ideal para este volumen. Para muchos negocios a la vez habría que pasar a PostgreSQL.
- La integración con Google la dejé lista pero no la probé con cuentas reales, porque necesita credenciales de cada negocio.

## ¿Lo quieres para tu negocio?

Puedo adaptarlo con tus servicios, tus horarios, tu marca y la integración que necesites (hoja de cálculo, calendario, WhatsApp u otro canal). Escríbeme por mi perfil de Workana o por [LinkedIn](https://www.linkedin.com/in/camilocharry).

---

**David Camilo Pardo Charry** · Desarrollador Full-Stack y automatización con Python · [GitHub @Chinyiskan](https://github.com/Chinyiskan)
