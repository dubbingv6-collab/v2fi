# xg-alertas

Alertas de dominancia por xG en vivo desde **ESPN**. Sistema automatizado que
monitorea partidos de 16 ligas y avisa por Telegram cuando el **favorito** está
a punto de marcar.

Las reglas están calibradas con un backtest de **199 partidos terminados**
(`python backtest.py`). Tasa de acierto: **64%** con la regla en vivo (ver Backtest).

## Cómo funciona

Un solo proceso (`bot.py`) hace todo y es el único que escribe en `data/`:

| Tarea | Cuándo |
|-------|--------|
| Selección de partidos | cada 3 horas |
| Vigilancia en vivo | cada 2 minutos mientras haya partidos |
| Resumen y reporte | a partir de las 09:00 (`ZONA_HORARIA`) |
| Archivo de partidos | automático, 30 h después del inicio |
| Guardado en git | cada 10 minutos y tras cada alerta |

GitHub Actions lo arranca cada 30 minutos (`fase3_vigilancia.yml`); los demás
workflows son solo manuales.

## Tipos de alerta

| Emoji | Tipo | Cuándo | Acierto medido |
|-------|------|--------|----------------|
| 🟠 | Dominancia xG | El **favorito** domina un **0-0**, min 20-49, diff ≥ 0.80 | 88% |
| ⏰ | Cierre | El **favorito** domina un **0-0**, min 50-60, diff ≥ 0.80 | 67% |
| 🔵 | Ampliación | El **favorito gana** y sigue dominando, min 20-55, diff ≥ 0.70 | 77% |
| 🎯 | xG vs Marcador | El **favorito pierde** pero domina de forma extrema (diff ≥ 1.50) | 100%* |
| 🔴 | No favorito domina | El underdog domina | **desactivado** |

\* Solo 2 casos en el backtest: se mantiene por ser una señal extrema, pero es
rara.

**Ninguna alerta se envía después del minuto 70.**

### Por qué el 🔴 está desactivado

En el backtest, cuando el *underdog* domina en xG, marca después solo el **46%**
de las veces (peor que una moneda). El mercado ya lo considera peor equipo y la
"dominancia" suele ser ruido de muestra pequeña. Se puede reactivar con la
variable de entorno `PERMITIR_NO_FAVORITO=1`, pero no se recomienda.

### Por qué solo 0-0 y no 1-1

Con 0-0 el equipo dominante marca después el **76%** de las veces. Con 1-1 baja
al **57%** (y al 37% en el conjunto de prueba): en un partido ya abierto, ambos
equipos han demostrado que pueden marcar y la ventaja de xG se diluye.

## Cómo se calcula el xG

ESPN no publica xG, pero sí las coordenadas de cada tiro en el play-by-play.
El sistema aplica un modelo logístico de distancia y ángulo al arco:

```
xG = sigmoid(-1.85 - 0.08·distancia_m + 2.40·ángulo_rad)
```

- Cabezazos: ×0.65
- Penales: 0.78
- Si el play-by-play está incompleto (<60% de los tiros del boxscore) se usa
  una estimación por volumen (SOT/off-target/bloqueados) para ambos equipos.

## Filtros anti-falsos positivos

- **Solo el favorito**: las alertas se emiten cuando domina el equipo favorito
  según las cuotas de ESPN. Se usa el flag `favorite` cuando existe y, si la liga
  solo publica el moneyline (Ecuador, Colombia, etc.), la cuota más baja. Si no
  hay cuotas, no se alerta.
- **Solo 0-0** para dominancia y cierre.
- **Dominio reciente**: el diff de los últimos 15 min debe ser ≥ 0.05, salvo
  que el diff acumulado sea ≥ 1.00.
- **Ocasiones claras**: al menos 1 ocasión con xG ≥ 0.30, salvo diff ≥ 1.00.
- **Contexto**: se descarta si el dominante juega con un expulsado o no acumula
  al menos 2 tiros a puerta.
- **Confirmación**: una señal marginal debe repetirse en dos lecturas seguidas.
- **Anti-repetición**: mínimo 6 min entre alertas del mismo partido y 15 min
  para el mismo tipo, salvo que el xG crezca ≥ 0.30.

## Seguimiento de acierto

Cada alerta guarda el equipo dominante y el marcador al momento del envío.
Después:

- ✅ **ACIERTO** si el dominante marca.
- ❌ **FALLO** si marca el rival primero o el partido termina sin gol del
  dominante.

Todo se guarda en `data/alertas_log.jsonl` (append-only), que **sobrevive a los
reinicios de la Fase 1**. Para ver el acumulado:

```bash
python alertas_log.py
```

## Backtest

```bash
python backtest.py               # mide el motor con la cache local
python backtest.py --recolectar  # vuelve a descargar partidos de ESPN
python -m unittest discover -s tests
```

199 partidos, 124 alertas:

| Medida | Alertas | Mismo minuto y marcador, sin filtro xG |
|---|---|---|
| Regla en vivo (el dominante marca primero) | 63.7% | 55.3% |
| El dominante marca en cualquier momento | 78.2% | 68.5% |

La cifra comparable con los mensajes ACIERTO/FALLO es la de la regla en vivo.
Los umbrales se ajustaron con estos mismos partidos, así que la ventaja real
puede ser menor. El xG estimado (sin coordenadas) no está medido.

## Estructura

```
bot.py                  -> proceso principal
monitor.py              -> alertas en vivo + ACIERTO/FALLO
xg_engine.py            -> reglas de alerta
fetch_data.py           -> ESPN: fixtures, tiros, xG, stats, cuotas
seleccionar_partidos.py -> lista de partidos
almacen.py              -> datos, historial, lecturas y git
resumen.py / reporte_diario.py / cerrar_resultados.py
data/lecturas/          -> cada lectura en vivo (para entrenar un modelo)
data/resultados.csv     -> resultados archivados
```

## Configuración

Umbrales en `xg_engine.py`:

- `UMBRAL_XG_DOMINANCIA = 0.80` — favorito empatando 0-0
- `UMBRAL_XG_AMPLIACION = 0.70` — favorito ganando
- `UMBRAL_XG_CIERRE = 0.80` — favorito 0-0 en tramo final
- `UMBRAL_XG_REMARCADA = 1.50` — favorito perdiendo pero dominando mucho
- `UMBRAL_XG_FUERTE = 0.90` — dominancia fuerte (se salta confirmación)
- `UMBRAL_XG_RECIENTE = 0.05` — xG diff mínimo en los últimos 15 min
- `LIMITE_ALERTAS = 70` — minuto máximo para cualquier alerta
- `VENTANA_DEDUPLICACION = 15` — minutos para no repetir el mismo tipo

Ligas en `fetch_data.py` → `LIGAS_ESPN`.

## Requisitos

- Python 3.12+
- `requests>=2.31.0`
- `tzdata`

## Secrets de GitHub Actions

| Nombre | Valor |
|--------|-------|
| `TELEGRAM_BOT_TOKEN` | Token de tu bot (@BotFather) |
| `TELEGRAM_CHAT_ID` | Tu chat ID |

Variables opcionales (Settings → Secrets and variables → Actions → Variables):
`ZONA_HORARIA` (por defecto `Europe/Istanbul`) y `PERMITIR_XG_ESTIMADO`
(`0` para descartar alertas sin coordenadas).
