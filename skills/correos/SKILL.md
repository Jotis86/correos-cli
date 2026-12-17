---
name: correos
description: Responde preguntas sobre Correos (España) con el CLI `correos`: dónde está un paquete, qué código postal tiene una dirección, qué oficina, Citypaq o buzón hay cerca, si está abierta ahora. Úsala cuando el usuario pegue un código de envío o pregunte por oficinas, horarios o códigos postales.
when_to_use: El usuario menciona Correos, un paquete, un envío, un código de seguimiento (PQ…, RR…ES, LX…), un código postal, una oficina de Correos, una taquilla Citypaq, un buzón o un punto de recogida. No es para otras empresas de mensajería (SEUR, MRW, GLS, Amazon Logistics).
---

# correos

`correos` es un CLI de solo lectura sin cuenta ni claves. Todo sale en JSON por stdout; los
errores van a stderr como JSON con un código de salida estable.

## Reglas

1. **No inventes datos.** Si un comando falla, di el error y su código.
2. **Los envíos caducan.** Correos solo guarda unos 6 meses. Código 4 en `seguir` significa
   "desconocido o caducado", no "perdido".
3. **El lugar es la primera sugerencia.** Mira `lugar.texto` y dilo si no coincide con lo que
   preguntó el usuario.
4. **Horarios de sábado poco fiables.** Si la respuesta trae `aviso`, transmítelo.
5. **No lances `correos watch` sin `--once`** en una conversación: se queda en bucle.
6. **Citypaq privados** (en centros de trabajo) están ocultos por defecto; no los recomiendes.
7. **Las fechas** son hora peninsular/local sin zona horaria.

## Comandos

| Comando | Devuelve |
| --- | --- |
| `correos seguir <código>` | `estado`, `fase` (2 en camino, 3 en entrega, 4 entregado), `entregado`, `ultimo_evento`, `eventos[]` |
| `correos seguir <c1> <c2>` | `envios[]` con `encontrado`, `count`, `entregados` |
| `correos validar <código>` | `valido`, `formato` (`upu_s10`/`correos_paq`/`otro`), `motivo` |
| `correos watch <código> --once` | `cambio`, `estado`, `entregado` |
| `correos cp "<dirección>"` | `codigo_postal`, `resultados[]` |
| `correos cp <CP>` | `municipio`, `provincia`, `nucleos[]`, `cercanos[]` |
| `correos zona <CP> --direccion "<dir>"` | GeoJSON con `properties.dentro` |
| `correos oficinas <lugar> [--abierta-ahora] [--sabado] [--cita-previa]` | `resultados[]` con `horario`, `telefono`, `abierta_ahora`, `distancia_m`, `url` |
| `correos puntos <lugar>` | comercios donde dejar o recoger paquetes |
| `correos citypaq <lugar>` | taquillas con `24h`, `abierta_ahora` |
| `correos buzones <lugar>` | buzones con `distancia_m` y `detalle` |

`<lugar>` es un CP, una dirección entre comillas o `--lat X --lon Y`. `--limit` y `--radio`
(metros) en todos los de lugar.

## Códigos de salida

| Código | Significado |
| --- | --- |
| 0 | Éxito |
| 2 | Argumentos inválidos |
| 4 | Sin datos (envío desconocido o caducado, dirección no encontrada) |
| 5 | Correos no disponible o bloqueo |
| 7 | La API ha cambiado |

## Recetas

¿Dónde está mi paquete?

```bash
correos seguir PQ0TST0000000000000001X
```

Responde con `estado` y `resumen`, y la fecha de `ultimo_evento`. Si `entregado` es `true`, dilo
primero.

¿Hay alguna oficina abierta ahora cerca de mí?

```bash
correos oficinas "Gran Vía 1 Madrid" --abierta-ahora --limit 3
```

¿Qué código postal tiene esta dirección?

```bash
correos cp "Calle Mayor 5 Logroño"
```
