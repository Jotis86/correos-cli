---
name: correos
description: Responde preguntas sobre Correos (España) con el CLI `correos`: dónde está un paquete, qué código postal tiene una dirección, qué oficina, Citypaq o buzón hay cerca, si está abierta ahora. Úsala cuando el usuario pegue un código de envío o pregunte por oficinas, horarios o códigos postales.
when_to_use: El usuario menciona Correos, un paquete, un envío, un código de seguimiento (PQ…, RR…ES, LX…), un código postal, una oficina de Correos, una taquilla Citypaq, un buzón o un punto de recogida. No es para otras empresas de mensajería (SEUR, MRW, GLS, Amazon Logistics).
---

# correos

`correos` es un CLI de solo lectura sin cuenta ni claves. Todo sale en JSON por stdout; los
errores van a stderr como JSON con un código de salida estable.

## Instalación

Si `correos --version` falla porque el comando no existe, no lo sustituyas por consultas a mano
a la web de Correos. Dile al usuario que lo instale (o pídele permiso para hacerlo tú) con uno de:

```bash
uv tool install correos-cli          # o: uv tool install 'correos-cli[mcp]' con servidor MCP
brew install Jotis86/tap/correos     # Homebrew, sin MCP
```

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
8. **`mis-envios` es del usuario.** Léela con `correos mis-envios`; no añadas ni quites envíos sin
   que te lo pida.
9. **Horarios calculados.** `--abierta-a`, `--cierra-despues` y `cierra_en_min` tienen en cuenta
   los festivos nacionales y autonómicos, pero no los locales. Si la fecha puede ser fiesta local,
   dilo.
10. **`parado` es un indicio**, no una pérdida: dilo así y sugiere reclamar si el usuario quiere.
    El umbral va en `umbral_parado_horas` (48 h laborables; 120 si viene del extranjero).
11. **`destino` es orientativo.** Da el enlace `mas_informacion` cuando hables de aduanas.

## Comandos

| Comando | Devuelve |
| --- | --- |
| `correos seguir <código> [--umbral-horas N]` | `estado`, `fase` (2 en camino, 3 en entrega, 4 entregado), `entregado`, `ultimo_evento`, `dias_en_transito`, `horas_sin_movimiento`, `parado`, `umbral_parado_horas`, `eventos[]` |
| `correos seguir <c1> <c2>` | `envios[]` con `encontrado`, `count`, `entregados` |
| `correos validar <código>` | `valido`, `formato` (`upu_s10`/`correos_paq`/`otro`), `motivo` |
| `correos seguir --file <fichero>` | igual que con varios códigos (máximo 50) |
| `correos mis-envios` | `mis_envios[]` con `nombre`, `estado`, `resumen`, `entregado`; `pendientes` |
| `correos mis-envios add <código> --nombre <n>` / `rm <código\|nombre>` / `limpiar` | gestiona la lista (solo si lo pide) |
| `correos watch <código> --once` / `watch --todos --once` | `cambio`, `estado`, `entregado`, `avisos`; con `--solo-fases 3,4` o `--silencio 23:00-08:00`, `aviso` (`omitido`, `aplazado`, `enviado_tras_silencio`) |
| `correos comprobar "<dirección con CP>"` | `correcto` (`true`/`false`/`null` sin CP), `cp_correos`, `confianza`, `motivo`; código 4 si no se puede comprobar |
| `correos destino <CP> [--desde <CP>]` | `destino.territorio`, `impuesto_indirecto`, `aduana_mercancias`, `explicacion`, `mas_informacion` |
| `correos cp "<dirección>"` | `codigo_postal`, `resultados[]` |
| `correos cp <CP>` | `municipio`, `provincia`, `nucleos[]`, `cercanos[]` |
| `correos cp --lat <lat> --lon <lon>` | `codigo_postal`, `verificado` (comprobado con el contorno) |
| `correos cerca <lugar>` | `resultados[]`: lo más cercano de cada `categoria` (oficina, citypaq, punto, buzon) |
| `correos zona <CP> --direccion "<dir>"` | GeoJSON con `properties.dentro` |
| `correos oficinas <lugar> [--abierta-ahora] [--sabado] [--cita-previa]` | `resultados[]` con `horario`, `telefono`, `abierta_ahora`, `cierra_en_min`, `distancia_m`, `url` |
| `correos oficinas <lugar> --abierta-a "sábado 11:00" --cierra-despues 20:00` | solo las abiertas en ese momento / después de esa hora |
| `correos puntos <lugar>` | comercios donde dejar o recoger paquetes |
| `correos citypaq <lugar>` | taquillas con `24h`, `abierta_ahora` |
| `correos buzones <lugar>` | buzones con `distancia_m` y `detalle` |

`<lugar>` es un CP, una dirección entre comillas o `--lat X --lon Y`. `--limit` y `--radio`
(metros) en todos los de lugar. `--format geojson` da los resultados como mapa.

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

¿Cómo van mis paquetes?

```bash
correos mis-envios
```

¿Qué tengo de Correos cerca?

```bash
correos cerca "Gran Vía 1 Madrid" --abierta-ahora
```

¿He puesto bien el CP?

```bash
correos comprobar "Calle de Alcalá 50, 28014 Madrid"
```

¿Hay que hacer algo especial para enviar a Tenerife?

```bash
correos destino 38001
```

¿Qué código postal tiene esta dirección?

```bash
correos cp "Calle Mayor 5 Logroño"
```
