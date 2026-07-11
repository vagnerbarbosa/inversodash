"""
Backend FastAPI para Dashboard do Inversor Solar
"""
import asyncio
import json
import logging
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Dict, Any, List, Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query, HTTPException, status, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, validator, constr, confloat
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
import schedule
import uvicorn

from inverter_reader import InverterReader, read_inverter_goodwe_lib, BR_TIMEZONE, now_brazil

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ============ PYDANTIC MODELS ============

class InverterStatusResponse(BaseModel):
    """Modelo de resposta para status do inversor"""
    timestamp: str
    connected: bool
    pv: Dict[str, Any]
    pv_strings: List[Dict[str, Any]]
    grid: Dict[str, Any]
    power: Dict[str, Any]
    meter: Dict[str, Any]
    temperature: Dict[str, Any]
    status: Dict[str, Any]
    energy: Dict[str, Any]
    diagnostics: Dict[str, Any]
    error: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "timestamp": "2026-07-05T15:00:00",
                "connected": True,
                "pv": {"total_power": 3500, "pv1_voltage": 350.5},
                "energy": {"daily": 18.5, "total": 230.0}
            }
        }


class HistoryQueryParams(BaseModel):
    """Parâmetros de consulta para histórico"""
    minutes: int = Field(default=60, ge=1, le=10080, description="Minutos de histórico (1-10080)")
    offset: int = Field(default=0, ge=0, le=10080, description="Minutos de offset em relação ao presente (0-10080)")

    @validator('minutes')
    def validate_minutes(cls, v):
        if v < 1:
            raise ValueError('minutes deve ser pelo menos 1')
        if v > 10080:  # 7 dias
            raise ValueError('minutes não pode exceder 10080 (7 dias)')
        return v

    @validator('offset')
    def validate_offset(cls, v):
        if v < 0:
            raise ValueError('offset não pode ser negativo')
        if v > 10080:  # 7 dias
            raise ValueError('offset não pode exceder 10080 (7 dias)')
        return v


class EnergyStatsQueryParams(BaseModel):
    """Parâmetros de consulta para estatísticas de energia"""
    period: str = Field(default="day", pattern="^(day|week|month|year)$")

    @validator('period')
    def validate_period(cls, v):
        allowed = ['day', 'week', 'month', 'year']
        if v not in allowed:
            raise ValueError(f'period deve ser um de: {", ".join(allowed)}')
        return v


class EconomyStatsResponse(BaseModel):
    """Modelo de resposta para estatísticas de economia"""
    tarifa_atual: float = Field(..., ge=0)
    bandeira: str
    custo_instalacao: float = Field(..., ge=0)
    data_instalacao: str
    daily: Dict[str, float]
    monthly: Dict[str, float]
    yearly: Dict[str, float]
    total: Dict[str, float]
    payback: Dict[str, Any]
    projection_25y: float


class HealthCheckResponse(BaseModel):
    """Modelo de resposta para health check"""
    status: str
    timestamp: str
    version: Optional[str] = "1.0.0"


class WebSocketMessage(BaseModel):
    """Modelo para mensagens WebSocket"""
    action: Optional[str] = Field(None, pattern="^(refresh|ping)$")
    timestamp: Optional[str] = None

    @validator('action')
    def validate_action(cls, v):
        if v is not None and v not in ['refresh', 'ping']:
            raise ValueError('action deve ser "refresh" ou "ping"')
        return v


# Configurações do InfluxDB
INFLUXDB_URL = os.getenv('INFLUXDB_URL', 'http://influxdb:8086')
INFLUXDB_TOKEN = os.getenv('INFLUXDB_TOKEN', '')
INFLUXDB_ORG = os.getenv('INFLUXDB_ORG', 'inversodash')
INFLUXDB_BUCKET = os.getenv('INFLUXDB_BUCKET', 'inversodash')

# Cliente InfluxDB (inicializado sob demanda)
influxdb_client = None
influxdb_write_api = None

def get_influxdb_client():
    """Retorna cliente InfluxDB, inicializando se necessário"""
    global influxdb_client, influxdb_write_api
    if influxdb_client is None and INFLUXDB_TOKEN:
        try:
            influxdb_client = InfluxDBClient(
                url=INFLUXDB_URL,
                token=INFLUXDB_TOKEN,
                org=INFLUXDB_ORG
            )
            influxdb_write_api = influxdb_client.write_api(write_options=SYNCHRONOUS)
            logger.info(f"InfluxDB client inicializado: {INFLUXDB_URL}")
        except Exception as e:
            logger.error(f"Erro ao conectar ao InfluxDB: {e}")
    return influxdb_client, influxdb_write_api

async def save_to_influxdb(data: Dict[str, Any]):
    """Salva dados do inversor no InfluxDB"""
    try:
        client, write_api = get_influxdb_client()
        if not write_api or not data.get("connected"):
            return

        timestamp = data.get("timestamp")
        if not timestamp:
            timestamp = datetime.now(BR_TIMEZONE).isoformat()

        # Criar ponto principal com dados do inversor
        point = Point("inverter_data") \
            .tag("device", "goodwe_inverter") \
            .time(timestamp)

        # Dados PV
        pv = data.get("pv", {})
        if pv.get("total_power") is not None:
            point = point.field("pv_total_power", float(pv["total_power"]))
        if pv.get("pv1_voltage") is not None:
            point = point.field("pv1_voltage", float(pv["pv1_voltage"]))
        if pv.get("pv1_current") is not None:
            point = point.field("pv1_current", float(pv["pv1_current"]))

        # Dados do Grid
        grid = data.get("grid", {})
        if grid.get("voltage") is not None:
            point = point.field("grid_voltage", float(grid["voltage"]))
        if grid.get("current") is not None:
            point = point.field("grid_current", float(grid["current"]))
        if grid.get("frequency") is not None:
            point = point.field("grid_frequency", float(grid["frequency"]))
        if grid.get("power_factor") is not None:
            point = point.field("power_factor", float(grid["power_factor"]))

        # Dados de Potência
        power = data.get("power", {})
        if power.get("active") is not None:
            point = point.field("power_active", float(power["active"]))
        if power.get("reactive") is not None:
            point = point.field("power_reactive", float(power["reactive"]))
        if power.get("apparent") is not None:
            point = point.field("power_apparent", float(power["apparent"]))

        # Temperaturas
        temp = data.get("temperature", {})
        if temp.get("inverter") is not None:
            point = point.field("temp_inverter", float(temp["inverter"]))
        if temp.get("heatsink") is not None:
            point = point.field("temp_heatsink", float(temp["heatsink"]))

        # Energia
        energy = data.get("energy", {})
        if energy.get("daily") is not None:
            point = point.field("energy_daily", float(energy["daily"]))
        if energy.get("total") is not None:
            point = point.field("energy_total", float(energy["total"]))

        # Salvar ponto
        write_api.write(bucket=INFLUXDB_BUCKET, record=point)

        # Salvar strings PV individualmente
        for string in data.get("pv_strings", []):
            string_point = Point("pv_string") \
                .tag("device", "goodwe_inverter") \
                .tag("string_id", str(string.get("string_id", 0))) \
                .time(timestamp) \
                .field("voltage", float(string.get("voltage", 0))) \
                .field("current", float(string.get("current", 0))) \
                .field("power", float(string.get("power", 0)))
            write_api.write(bucket=INFLUXDB_BUCKET, record=string_point)

        logger.debug(f"Dados salvos no InfluxDB: {timestamp}")

    except Exception as e:
        import traceback
        logger.error(f"Erro ao salvar no InfluxDB: {e}")
        logger.error(f"Traceback: {traceback.format_exc()}")

# Dados em memória (para histórico)
historical_data: List[Dict[str, Any]] = []
MAX_HISTORY = 10080  # 7 dias em minutos

current_data: Dict[str, Any] = {
    "timestamp": now_brazil().isoformat(),
    "connected": False,
    "pv": {"pv1_voltage": 0, "pv1_current": 0, "pv1_power": 0, "total_power": 0},
    "grid": {"voltage": 0, "current": 0, "frequency": 0},
    "power": {"output": 0},
    "temperature": {"inverter": 0, "heatsink": 0},
    "energy": {"daily": 0, "total": 0},
    "status": {"work_mode": "Unknown", "error_code": 0}
}

# Clientes WebSocket ativos
websocket_clients: List[WebSocket] = []


async def read_inverter_data():
    """Lê dados do inversor periodicamente com timeout"""
    global current_data, historical_data

    data = None

    # PULAR goodwe - ir direto para pymodbus (mais rápido e confiável)
    # A biblioteca goodwe tem delays internos muito longos
    try:
        reader = InverterReader()
        data = await asyncio.wait_for(reader.read_all_data(), timeout=10.0)
    except asyncio.TimeoutError:
        logger.error("Timeout na leitura Modbus")
        data = {
            "timestamp": now_brazil().isoformat(),
            "connected": False,
            "error": "Timeout na leitura",
            "pv": {"total_power": 0},
            "grid": {},
            "power": {"output": 0},
            "temperature": {},
            "energy": {"daily": 0, "total": 0},
            "status": {"work_mode": "Desconhecido"}
        }
    except Exception as e:
        logger.error(f"Erro na leitura Modbus: {e}")
        data = {
            "timestamp": now_brazil().isoformat(),
            "connected": False,
            "error": str(e),
            "pv": {"total_power": 0},
            "grid": {},
            "power": {"output": 0},
            "temperature": {},
            "energy": {"daily": 0, "total": 0},
            "status": {"work_mode": "Desconhecido"}
        }

    # Atualizar dados atuais
    current_data = data

    # Adicionar ao histórico apenas se conectado
    if data.get("connected"):
        historical_data.append(data)
        if len(historical_data) > MAX_HISTORY:
            historical_data.pop(0)

    # Broadcast para clientes WebSocket
    await broadcast_message({
        "type": "data_update",
        "data": current_data
    })

    # Salvar dados no InfluxDB
    if data.get("connected"):
        await save_to_influxdb(data)

    logger.info(f"Dados: Connected={data.get('connected')}, "
               f"PV={data.get('pv', {}).get('total_power', 0)}W, "
               f"Energy={data.get('energy', {}).get('daily', 0)}kWh")


async def broadcast_message(message: Dict[str, Any]):
    """Envia mensagem para todos os clientes WebSocket"""
    disconnected = []
    for client in websocket_clients:
        try:
            await client.send_json(message)
        except:
            disconnected.append(client)

    # Remover desconectados
    for client in disconnected:
        if client in websocket_clients:
            websocket_clients.remove(client)


async def scheduler_loop():
    """Loop de agendamento para leitura periódica"""
    # Agendar leitura a cada 30 segundos
    schedule.every(30).seconds.do(lambda: asyncio.create_task(read_inverter_data()))

    while True:
        schedule.run_pending()
        await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Gerenciamento de ciclo de vida da aplicação"""
    # Inicialização
    logger.info("Iniciando serviço de leitura do inversor...")
    asyncio.create_task(scheduler_loop())

    # Primeira leitura
    await read_inverter_data()

    yield

    # Finalização
    logger.info("Encerrando serviço...")


# Criar app FastAPI
app = FastAPI(
    title="InversoDash API",
    description="API para monitoramento do Inversor Solar Goodwe",
    version="1.0.0",
    lifespan=lifespan
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============= ROTAS API =============

@app.get("/api/status", response_model=InverterStatusResponse)
async def get_status():
    """
    Retorna status atual do inversor.

    Inclui dados de geração PV, grid, temperaturas, energia e diagnósticos.
    """
    return current_data


@app.get("/api/history")
async def get_history(params: HistoryQueryParams = Depends()):
    """
    Retorna histórico de dados.

    - **minutes**: Quantidade de minutos de histórico (1-10080, padrão: 60)
    - **offset**: Minutos de offset em relação ao presente (0-10080, padrão: 0)
      Útil para navegar no histórico. Ex: offset=60 mostra dados de 1h atrás
    """
    # Calcula o range de tempo baseado no offset
    end_time = now_brazil() - timedelta(minutes=params.offset)
    start_time = end_time - timedelta(minutes=params.minutes)

    # Tenta buscar do InfluxDB primeiro (mais completo)
    influx_data = await query_influxdb_history(start_time, end_time)

    # Se InfluxDB retornou dados, usa eles (mesmo que lista vazia, é o resultado real)
    # Só usa fallback se InfluxDB retornou None (erro de conexão)
    if influx_data is not None:
        return {
            "count": len(influx_data),
            "data": influx_data,
            "period": {
                "start": start_time.isoformat(),
                "end": end_time.isoformat(),
                "offset_minutes": params.offset
            }
        }

    # Fallback: usa dados em memória (apenas se InfluxDB falhou completamente)
    filtered = [
        d for d in historical_data
        if start_time <= datetime.fromisoformat(d.get("timestamp", "1970-01-01T00:00:00")) <= end_time
    ]

    return {
        "count": len(filtered),
        "data": filtered,
        "period": {
            "start": start_time.isoformat(),
            "end": end_time.isoformat(),
            "offset_minutes": params.offset
        }
    }


async def query_influxdb_history(start: datetime, end: datetime) -> Optional[list]:
    """Consulta o InfluxDB para obter histórico completo de dados.

    Retorna:
        - list: Lista de dados (pode ser vazia se não houver dados no período)
        - None: Em caso de erro na consulta (para fallback)
    """
    try:
        client, _ = get_influxdb_client()
        if not client:
            logger.warning("InfluxDB client não disponível, usando fallback")
            return None

        query = f'''
from(bucket: "{INFLUXDB_BUCKET}")
  |> range(start: {start.isoformat()}, stop: {end.isoformat()})
  |> filter(fn: (r) => r._measurement == "inverter_data")
  |> pivot(rowKey:["_time"], columnKey: ["_field"], valueColumn: "_value")
  |> sort(columns: ["_time"])
'''
        result = client.query_api().query(query, org=INFLUXDB_ORG)

        data = []
        for table in result:
            for record in table.records:
                # Converte o registro do InfluxDB para o formato esperado
                item = {
                    "timestamp": record.get_time().astimezone(BR_TIMEZONE).isoformat(),
                    "connected": True,
                    "pv": {
                        "total_power": record.values.get("pv_total_power", 0),
                        "pv1_voltage": record.values.get("pv1_voltage", 0)
                    },
                    "power": {
                        "output": record.values.get("power_active", 0)
                    },
                    "grid": {
                        "voltage": record.values.get("grid_voltage", 0),
                        "frequency": record.values.get("grid_frequency", 0)
                    },
                    "temperature": {
                        "inverter": record.values.get("temp_inverter", 0)
                    },
                    "energy": {
                        "daily": record.values.get("energy_daily", 0)
                    }
                }
                data.append(item)

        logger.info(f"InfluxDB: {len(data)} registros encontrados de {start} até {end}")
        return data
    except Exception as e:
        logger.error(f"Erro ao consultar histórico do InfluxDB: {e}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        return None  # Retorna None para indicar erro (usar fallback)


@app.get("/api/stats")
async def get_stats():
    """Retorna estatísticas calculadas"""
    if not historical_data:
        return {"error": "Sem dados históricos"}

    # Calcular estatísticas
    pv_powers = [d.get("pv", {}).get("total_power", 0) for d in historical_data if d.get("pv")]
    temps = [d.get("temperature", {}).get("inverter", 0) for d in historical_data if d.get("temperature")]

    if pv_powers:
        avg_pv = sum(pv_powers) / len(pv_powers)
        max_pv = max(pv_powers)
        min_pv = min(pv_powers)
    else:
        avg_pv = max_pv = min_pv = 0

    if temps:
        avg_temp = sum(temps) / len(temps)
        max_temp = max(temps)
    else:
        avg_temp = max_temp = 0

    return {
        "pv_power": {
            "average": round(avg_pv, 2),
            "maximum": round(max_pv, 2),
            "minimum": round(min_pv, 2),
            "current": current_data.get("pv", {}).get("total_power", 0)
        },
        "temperature": {
            "average": round(avg_temp, 2),
            "maximum": round(max_temp, 2),
            "current": current_data.get("temperature", {}).get("inverter", 0)
        },
        "energy": {
            "daily": current_data.get("energy", {}).get("daily", 0),
            "total": current_data.get("energy", {}).get("total", 0)
        }
    }


# ============= WEBSOCKET =============

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """Endpoint WebSocket para streaming em tempo real"""
    await websocket.accept()
    websocket_clients.append(websocket)

    # Enviar dados atuais ao conectar
    await websocket.send_json({
        "type": "data_update",
        "data": current_data
    })

    try:
        while True:
            # Aguardar mensagens do cliente (heartbeat ou comandos)
            data = await websocket.receive_text()
            msg = json.loads(data)

            if msg.get("action") == "refresh":
                # Forçar atualização
                await read_inverter_data()
            elif msg.get("action") == "ping":
                # Heartbeat
                await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        websocket_clients.remove(websocket)
        logger.info("Cliente WebSocket desconectado")
    except Exception as e:
        logger.error(f"Erro WebSocket: {e}")
        if websocket in websocket_clients:
            websocket_clients.remove(websocket)


# ============= ENERGY STATISTICS =============

def query_influxdb_energy(start: datetime, end: datetime) -> Dict[str, float]:
    """Consulta o InfluxDB para obter dados de energia diária"""
    try:
        client, _ = get_influxdb_client()
        if not client:
            return {}

        # Query Flux para obter último valor diário de energy_daily
        # Usando timezone America/Sao_Paulo para agrupar corretamente por dia
        # Usando 'last' em vez de 'max' porque energy_daily é um contador diário
        query = f'''
import "timezone"

from(bucket: "{INFLUXDB_BUCKET}")
  |> range(start: {start.isoformat()}, stop: {end.isoformat()})
  |> filter(fn: (r) => r._measurement == "inverter_data" and r._field == "energy_daily")
  |> aggregateWindow(every: 1d, fn: last, createEmpty: false, timeSrc: "_start", location: timezone.location(name: "America/Sao_Paulo"))
  |> yield(name: "daily_last")
'''
        result = client.query_api().query(query, org=INFLUXDB_ORG)

        daily_data = {}
        for table in result:
            for record in table.records:
                # Converter para timezone local
                from datetime import timezone as dt_timezone
                utc_time = record.get_time()
                # Converter UTC para horário de Brasília (UTC-3)
                local_time = utc_time.astimezone(BR_TIMEZONE)
                day = local_time.date()
                value = record.get_value()
                if value is not None and value > 0:
                    day_str = str(day)
                    # Manter o valor máximo para cada dia
                    if day_str not in daily_data or value > daily_data[day_str]:
                        daily_data[day_str] = float(value)

        return daily_data
    except Exception as e:
        logger.error(f"Erro ao consultar InfluxDB: {e}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        return {}
        return {}


def calculate_energy_stats(period: str) -> Dict[str, Any]:
    """Calcula estatísticas de energia por período usando dados do InfluxDB"""
    global historical_data

    now = now_brazil()
    stats = {
        "period": period,
        "current": 0.0,
        "previous": 0.0,
        "average": 0.0,
        "change_percent": 0.0,
        "peak_day": None
    }

    try:
        if period == "day":
            # Hoje (desde a última meia-noite)
            today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            yesterday_start = today_start - timedelta(days=1)
            week_ago = today_start - timedelta(days=7)

            # Consultar InfluxDB para os últimos 7 dias
            influx_data = query_influxdb_energy(week_ago, now + timedelta(days=1))

            today_str = str(today_start.date())
            yesterday_str = str(yesterday_start.date())

            stats["current"] = influx_data.get(today_str, 0.0)
            stats["previous"] = influx_data.get(yesterday_str, 0.0)

            # Calcular média dos últimos 7 dias
            week_values = [v for k, v in influx_data.items() if k >= str(week_ago.date())]
            if week_values:
                stats["average"] = sum(week_values) / len(week_values)

        elif period == "week":
            # Esta semana (domingo a hoje)
            week_start = now - timedelta(days=now.weekday() + 1)  # Domingo
            week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
            last_week_start = week_start - timedelta(weeks=1)
            two_weeks_ago = last_week_start - timedelta(weeks=1)

            # Consultar InfluxDB para 2 semanas de dados
            influx_data = query_influxdb_energy(two_weeks_ago, now + timedelta(days=1))

            # Somar valores desta semana
            current_week_sum = sum(v for k, v in influx_data.items()
                                   if str(week_start.date()) <= k < str(now.date() + timedelta(days=1)))
            # Somar valores da semana passada
            last_week_sum = sum(v for k, v in influx_data.items()
                                if str(last_week_start.date()) <= k < str(week_start.date()))

            stats["current"] = current_week_sum
            stats["previous"] = last_week_sum

            # Média semanal
            if influx_data:
                total_days = len(influx_data)
                total_energy = sum(influx_data.values())
                stats["average"] = total_energy / max(total_days / 7, 1)

        elif period == "month":
            # Este mês
            month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            last_month = month_start - timedelta(days=1)
            last_month_start = last_month.replace(day=1)
            two_months_ago = last_month_start - timedelta(days=30)

            # Consultar InfluxDB para 2 meses de dados
            influx_data = query_influxdb_energy(two_months_ago, now + timedelta(days=1))

            # Somar valores deste mês
            current_month_sum = sum(v for k, v in influx_data.items()
                                      if str(month_start.date()) <= k < str((now + timedelta(days=1)).date()))
            # Somar valores do mês passado
            last_month_sum = sum(v for k, v in influx_data.items()
                                   if str(last_month_start.date()) <= k < str(month_start.date()))

            stats["current"] = current_month_sum
            stats["previous"] = last_month_sum

            # Média mensal
            if influx_data:
                total_days = len(influx_data)
                total_energy = sum(influx_data.values())
                stats["average"] = total_energy / max(total_days / 30, 1)

        elif period == "year":
            # Este ano
            year_start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
            last_year_start = year_start.replace(year=year_start.year - 1)
            two_years_ago = last_year_start.replace(year=last_year_start.year - 1)

            # Consultar InfluxDB para 2 anos de dados
            influx_data = query_influxdb_energy(two_years_ago, now + timedelta(days=1))

            # Somar valores deste ano
            current_year_sum = sum(v for k, v in influx_data.items()
                                     if str(year_start.date()) <= k < str((now + timedelta(days=1)).date()))
            # Somar valores do ano passado
            last_year_sum = sum(v for k, v in influx_data.items()
                                  if str(last_year_start.date()) <= k < str(year_start.date()))

            stats["current"] = current_year_sum
            stats["previous"] = last_year_sum

            # Média anual
            if influx_data:
                total_days = len(influx_data)
                total_energy = sum(influx_data.values())
                stats["average"] = total_energy / max(total_days / 365, 1)

        # Calcular porcentagem de mudança
        if stats["previous"] > 0:
            stats["change_percent"] = round(((stats["current"] - stats["previous"]) / stats["previous"]) * 100, 1)
        elif stats["current"] > 0:
            stats["change_percent"] = 100.0

        # Encontrar dia de pico (dos dados consultados)
        if influx_data:
            peak_day_str = max(influx_data.keys(), key=lambda k: influx_data[k])
            stats["peak_day"] = {
                "date": peak_day_str,
                "energy": round(influx_data[peak_day_str], 2)
            }

        # Arredondar valores
        stats["current"] = round(stats["current"], 2)
        stats["previous"] = round(stats["previous"], 2)
        stats["average"] = round(stats["average"], 2)

    except Exception as e:
        logger.error(f"Erro ao calcular estatísticas: {e}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")

    return stats


@app.get("/api/stats/energy")
async def get_energy_stats(params: EnergyStatsQueryParams = Depends()):
    """
    Retorna estatísticas de energia por período.

    - **period**: Período de agregação (day, week, month, year)

    Retorna:
    - **current**: Valor atual do período (kWh)
    - **previous**: Valor do período anterior (kWh)
    - **average**: Média (kWh)
    - **change_percent**: Variação percentual (%)
    - **peak_day**: Dia de pico com data e energia
    """
    stats = calculate_energy_stats(params.period)
    return stats


# ============= ECONOMY CALCULATION =============

# Configuração de tarifa (Energisa PB - valor padrão: R$ 0,77/kWh)
# Pode ser ajustado via variável de ambiente
import os

TARIFA_PADRAO = float(os.getenv('TARIFA_KWH', '0.77'))
BANDEIRA_ATUAL = os.getenv('BANDEIRA_TARIFARIA', 'verde')  # verde, amarela, vermelha_p1, vermelha_p2

# Acréscimos de bandeira (Energisa PB)
BANDEIRA_ACRESCIMO = {
    'verde': 0.0,
    'amarela': 0.020,
    'vermelha_p1': 0.045,
    'vermelha_p2': 0.065
}

# Configurações de economia (em memória - em produção usar banco de dados)
economy_config = {
    'tarifa_kwh': TARIFA_PADRAO,
    'bandeira': BANDEIRA_ATUAL,
    'custo_instalacao': float(os.getenv('CUSTO_INSTALACAO', '25000')),  # Custo do sistema em R$
    'data_instalacao': os.getenv('DATA_INSTALACAO', now_brazil().strftime('%Y-%m-%d'))
}

# Histórico de economia calculada (em memória)
economy_history = []

def get_tarifa_efetiva():
    """Retorna a tarifa efetiva com acréscimo de bandeira"""
    tarifa_base = economy_config['tarifa_kwh']
    acrescimo = BANDEIRA_ACRESCIMO.get(economy_config['bandeira'], 0.0)
    return tarifa_base + acrescimo

def calculate_economy_stats():
    """Calcula estatísticas de economia em reais usando dados do InfluxDB"""
    global economy_config

    now = now_brazil()
    tarifa_efetiva = get_tarifa_efetiva()

    stats = {
        'tarifa_atual': round(tarifa_efetiva, 4),
        'bandeira': economy_config['bandeira'],
        'custo_instalacao': economy_config['custo_instalacao'],
        'data_instalacao': economy_config['data_instalacao'],
        'daily': {'energy_kwh': 0.0, 'value_brl': 0.0},
        'monthly': {'energy_kwh': 0.0, 'value_brl': 0.0},
        'yearly': {'energy_kwh': 0.0, 'value_brl': 0.0},
        'total': {'energy_kwh': 0.0, 'value_brl': 0.0},
        'payback': {'percent': 0.0, 'years': 0.0, 'remaining_brl': 0.0},
        'projection_25y': 0.0
    }

    try:
        # Data de instalação
        try:
            install_date = datetime.strptime(economy_config['data_instalacao'], '%Y-%m-%d').date()
        except:
            install_date = now.date()

        # Consultar todos os dados desde a instalação
        install_datetime = datetime.combine(install_date, datetime.min.time()).replace(tzinfo=BR_TIMEZONE)
        influx_data = query_influxdb_energy(install_datetime, now + timedelta(days=1))

        if not influx_data:
            # Fallback: usar dados em memória
            logger.warning("Sem dados no InfluxDB, usando memória")
            return calculate_economy_from_memory()

        today_str = str(now.date())
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        year_start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)

        # Economia do dia atual
        daily_energy = influx_data.get(today_str, 0.0)
        stats['daily']['energy_kwh'] = round(daily_energy, 2)
        stats['daily']['value_brl'] = round(daily_energy * tarifa_efetiva, 2)

        # Economia do mês atual (soma de todos os dias do mês atual)
        monthly_energy = sum(v for k, v in influx_data.items()
                             if k >= str(month_start.date()) and k <= today_str)
        stats['monthly']['energy_kwh'] = round(monthly_energy, 2)
        stats['monthly']['value_brl'] = round(monthly_energy * tarifa_efetiva, 2)

        # Economia do ano atual
        yearly_energy = sum(v for k, v in influx_data.items()
                            if k >= str(year_start.date()) and k <= today_str)
        stats['yearly']['energy_kwh'] = round(yearly_energy, 2)
        stats['yearly']['value_brl'] = round(yearly_energy * tarifa_efetiva, 2)

        # Economia total desde a instalação
        total_energy = sum(influx_data.values())
        total_value = total_energy * tarifa_efetiva
        stats['total']['energy_kwh'] = round(total_energy, 2)
        stats['total']['value_brl'] = round(total_value, 2)

        # Cálculo de payback
        if economy_config['custo_instalacao'] > 0:
            payback_percent = min((total_value / economy_config['custo_instalacao']) * 100, 100)
            stats['payback']['percent'] = round(payback_percent, 1)
            stats['payback']['remaining_brl'] = round(max(economy_config['custo_instalacao'] - total_value, 0), 2)

            # Tempo estimado para payback completo
            dias_desde_instalacao = (now.date() - install_date).days
            if dias_desde_instalacao > 0 and total_value > 0:
                economia_diaria = total_value / dias_desde_instalacao
                dias_restantes = stats['payback']['remaining_brl'] / economia_diaria if economia_diaria > 0 else 0
                stats['payback']['years'] = round(dias_restantes / 365, 1)

            # Projeção para 25 anos (vida útil do sistema)
            if dias_desde_instalacao > 0:
                media_diaria = total_energy / dias_desde_instalacao
                projecao_25anos = media_diaria * 365 * 25 * tarifa_efetiva
                stats['projection_25y'] = round(projecao_25anos, 2)

    except Exception as e:
        logger.error(f"Erro ao calcular economia: {e}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")

    return stats


def calculate_economy_from_memory():
    """Calcula economia usando apenas dados em memória (fallback)"""
    global historical_data, economy_config

    now = now_brazil()
    tarifa_efetiva = get_tarifa_efetiva()

    stats = {
        'tarifa_atual': round(tarifa_efetiva, 4),
        'bandeira': economy_config['bandeira'],
        'custo_instalacao': economy_config['custo_instalacao'],
        'data_instalacao': economy_config['data_instalacao'],
        'daily': {'energy_kwh': 0.0, 'value_brl': 0.0},
        'monthly': {'energy_kwh': 0.0, 'value_brl': 0.0},
        'yearly': {'energy_kwh': 0.0, 'value_brl': 0.0},
        'total': {'energy_kwh': 0.0, 'value_brl': 0.0},
        'payback': {'percent': 0.0, 'years': 0.0, 'remaining_brl': 0.0},
        'projection_25y': 0.0
    }

    if not historical_data:
        return stats

    try:
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        year_start = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)

        try:
            install_date = datetime.strptime(economy_config['data_instalacao'], '%Y-%m-%d').date()
        except:
            install_date = now.date()

        daily_max = {}
        for d in historical_data:
            day = datetime.fromisoformat(d.get("timestamp", "")).date()
            if day >= install_date:
                energy = d.get("energy", {}).get("daily", 0)
                daily_max[day] = max(daily_max.get(day, 0), energy)

        # Dia atual
        today_energy = daily_max.get(now.date(), 0.0)
        stats['daily']['energy_kwh'] = round(today_energy, 2)
        stats['daily']['value_brl'] = round(today_energy * tarifa_efetiva, 2)

        # Mês atual
        month_energy = sum(v for k, v in daily_max.items() if k >= month_start.date())
        stats['monthly']['energy_kwh'] = round(month_energy, 2)
        stats['monthly']['value_brl'] = round(month_energy * tarifa_efetiva, 2)

        # Ano atual
        year_energy = sum(v for k, v in daily_max.items() if k >= year_start.date())
        stats['yearly']['energy_kwh'] = round(year_energy, 2)
        stats['yearly']['value_brl'] = round(year_energy * tarifa_efetiva, 2)

        # Total
        total_energy = sum(daily_max.values())
        total_value = total_energy * tarifa_efetiva
        stats['total']['energy_kwh'] = round(total_energy, 2)
        stats['total']['value_brl'] = round(total_value, 2)

        # Payback
        if economy_config['custo_instalacao'] > 0:
            payback_percent = min((total_value / economy_config['custo_instalacao']) * 100, 100)
            stats['payback']['percent'] = round(payback_percent, 1)
            stats['payback']['remaining_brl'] = round(max(economy_config['custo_instalacao'] - total_value, 0), 2)

            dias_desde_instalacao = (now.date() - install_date).days
            if dias_desde_instalacao > 0 and total_value > 0:
                economia_diaria = total_value / dias_desde_instalacao
                dias_restantes = stats['payback']['remaining_brl'] / economia_diaria if economia_diaria > 0 else 0
                stats['payback']['years'] = round(dias_restantes / 365, 1)

            if dias_desde_instalacao > 0:
                media_diaria = total_energy / dias_desde_instalacao
                projecao_25anos = media_diaria * 365 * 25 * tarifa_efetiva
                stats['projection_25y'] = round(projecao_25anos, 2)

    except Exception as e:
        logger.error(f"Erro ao calcular economia (memória): {e}")

    return stats


class EconomyConfigUpdate(BaseModel):
    """Modelo para atualização de configuração de economia"""
    tarifa_kwh: Optional[confloat(gt=0, lt=10)] = Field(None, description="Tarifa por kWh em R$")
    bandeira: Optional[constr(pattern="^(verde|amarela|vermelha_p1|vermelha_p2)$")] = Field(None, description="Bandeira tarifária")
    custo_instalacao: Optional[confloat(gt=0)] = Field(None, description="Custo total da instalação em R$")
    data_instalacao: Optional[constr(pattern="^\\d{4}-\\d{2}-\\d{2}$")] = Field(None, description="Data de instalação (YYYY-MM-DD)")


@app.get("/api/economy", response_model=EconomyStatsResponse)
async def get_economy_stats():
    """
    Retorna estatísticas de economia em reais.

    Inclui economia diária, mensal, anual, total e projeção de 25 anos.
    """
    stats = calculate_economy_stats()
    return stats


@app.get("/api/economy/config")
async def get_economy_config():
    """Retorna configuração atual de economia"""
    return {
        'tarifa_kwh': economy_config['tarifa_kwh'],
        'bandeira': economy_config['bandeira'],
        'custo_instalacao': economy_config['custo_instalacao'],
        'data_instalacao': economy_config['data_instalacao']
    }


@app.post("/api/economy/config")
async def update_economy_config(config: EconomyConfigUpdate):
    """
    Atualiza configuração de economia.

    Campos opcionais - apenas envie os que deseja atualizar.
    """
    global economy_config

    try:
        update_data = config.dict(exclude_unset=True)

        if 'tarifa_kwh' in update_data:
            economy_config['tarifa_kwh'] = update_data['tarifa_kwh']
        if 'bandeira' in update_data:
            economy_config['bandeira'] = update_data['bandeira']
        if 'custo_instalacao' in update_data:
            economy_config['custo_instalacao'] = update_data['custo_instalacao']
        if 'data_instalacao' in update_data:
            economy_config['data_instalacao'] = update_data['data_instalacao']

        return {"success": True, "config": economy_config}
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ============= HEALTH CHECK =============

@app.get("/health", response_model=HealthCheckResponse)
async def health_check():
    """
    Health check endpoint.

    Retorna status da aplicação e timestamp atual.
    """
    return {
        "status": "healthy",
        "timestamp": now_brazil().isoformat(),
        "version": "1.0.0"
    }


# ============= DEBUG ENDPOINTS =============

@app.get("/api/debug/scan")
async def debug_scan_registers(start: int = 30000, end: int = 30200):
    """
    Endpoint para escanear registradores Modbus (apenas para debug).
    """
    from inverter_reader import InverterReader
    reader = InverterReader()

    if not await reader.connect():
        return {"error": "Não foi possível conectar ao inversor"}

    results = {}
    try:
        # Escanear range
        for addr in range(start, end, 1):
            regs = reader.read_register(addr, 1)
            if regs:
                val = regs[0]
                # Filtrar valores que parecem dados reais (não 0, 65535, etc)
                if val != 0 and val != 65535 and val < 65000:
                    results[addr] = {"raw": val, "scale_0.1": val * 0.1, "scale_0.01": val * 0.01}
    finally:
        reader.disconnect()

    return {
        "range": f"{start}-{end}",
        "found_count": len(results),
        "registers": results
    }


@app.get("/api/debug/scan-pv")
async def debug_scan_pv_registers():
    """
    Escanear especificamente registradores PV (30000-30200 e 35000-35200).
    """
    from inverter_reader import InverterReader
    reader = InverterReader()

    if not await reader.connect():
        return {"error": "Não foi possível conectar ao inversor"}

    pv_candidates = []
    try:
        # Escanear range 30000-30100
        for addr in range(30000, 30100, 1):
            regs = reader.read_register(addr, 1)
            if regs:
                val = regs[0]
                # Valores típicos de tensão PV: 200-600V (escala 0.1 = 2000-6000 raw)
                if 1500 < val < 8000:
                    pv_candidates.append({"addr": addr, "raw": val, "voltage_v": val * 0.1})

        # Escanear range 35000-35200
        for addr in range(35000, 35200, 1):
            regs = reader.read_register(addr, 1)
            if regs:
                val = regs[0]
                if 1500 < val < 8000:
                    pv_candidates.append({"addr": addr, "raw": val, "voltage_v": val * 0.1})
    finally:
        reader.disconnect()

    return {
        "pv_voltage_candidates": pv_candidates,
        "count": len(pv_candidates)
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
