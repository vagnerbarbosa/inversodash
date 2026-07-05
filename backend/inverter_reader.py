"""
Módulo para leitura do inversor Goodwe via Modbus TCP
Usando registradores corretos da família DT baseado em:
- https://github.com/MiG-41/Modbus-GoodWe-DT
- https://github.com/marcelblijleven/goodwe
"""
import asyncio
import logging
from typing import Dict, Any, Optional
from datetime import datetime
from zoneinfo import ZoneInfo
import struct
import socket

# Timezone Brasil (São Paulo)
BR_TIMEZONE = ZoneInfo("America/Sao_Paulo")

def now_brazil():
    """Retorna datetime atual no timezone Brasil"""
    return datetime.now(BR_TIMEZONE)

from pymodbus.client import ModbusTcpClient

logger = logging.getLogger(__name__)

class InverterReader:
    """Classe para ler dados do inversor Goodwe"""

    def __init__(self, host: str = None, port: int = 502):
        if host is None:
            import os
            host = os.getenv('INVERTER_IP', '127.0.0.1')
        self.host = host
        self.port = port
        self.client = None

    async def connect(self) -> bool:
        """Conecta ao inversor via Modbus TCP com timeout"""
        try:
            # Primeiro testar se conseguimos conectar no socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(3)  # 3 segundos timeout
            result = sock.connect_ex((self.host, self.port))
            sock.close()

            if result != 0:
                logger.warning(f"Não foi possível conectar ao inversor em {self.host}:{self.port}")
                return False

            # Se socket conectou, criar cliente Modbus
            self.client = ModbusTcpClient(
                self.host,
                port=self.port,
                timeout=3,
                retries=0,
                retry_on_empty=False
            )
            return self.client.connect()
        except socket.timeout:
            logger.error(f"Timeout ao conectar ao inversor {self.host}:{self.port}")
            return False
        except Exception as e:
            logger.error(f"Erro ao conectar: {e}")
            return False

    def disconnect(self):
        """Desconecta do inversor"""
        if self.client:
            self.client.close()
            self.client = None

    def read_register(self, address: int, count: int = 1, slave: int = None) -> Optional[list]:
        """Lê registradores do inversor"""
        try:
            # Tentar diferentes slave IDs se não especificado
            slaves_to_try = [slave] if slave else [247, 1, 255, 0]
            for s in slaves_to_try:
                result = self.client.read_holding_registers(address, count, slave=s)
                if not result.isError():
                    return result.registers
            # Se todos falharem, retornar None
            return None
        except Exception as e:
            logger.debug(f"Erro na leitura endereço {address}: {e}")
            return None

    def scan_registers(self, start: int, end: int) -> Dict[int, list]:
        """Escaneia um range de registradores para descobrir quais existem"""
        found = {}
        for addr in range(start, end, 1):
            regs = self.read_register(addr, 1)
            if regs:
                found[addr] = regs
        return found

    def parse_value(self, registers: list, signed: bool = False, scale: float = 1.0) -> float:
        """Converte registradores para valor numérico"""
        if len(registers) == 1:
            value = registers[0]
            if signed and value > 32767:
                value -= 65536
            return value * scale
        elif len(registers) == 2:
            # 32-bit value
            value = (registers[0] << 16) | registers[1]
            if signed and value > 2147483647:
                value -= 4294967296
            return value * scale
        return 0.0

    async def read_all_data(self) -> Dict[str, Any]:
        """Lê todos os dados do inversor usando registradores corretos para Goodwe DT"""
        data = {
            "timestamp": now_brazil().isoformat(),
            "connected": False,
            "pv": {"total_power": 0},
            "pv_strings": [],
            "grid": {},
            "power": {"output": 0},
            "meter": {},
            "temperature": {},
            "status": {"work_mode": "Desconhecido"},
            "energy": {"daily": 0, "total": 0},
            "diagnostics": {}
        }

        if not await self.connect():
            data["error"] = "Não foi possível conectar ao inversor"
            return data

        try:
            # REGISTRADORES GOODWE DT (testados e funcionando)
            # Baseado em testes reais com o inversor

            # === PV DADOS ===
            # GW3300-XS-30: 1 MPPT, 1 String
            # Apenas ler tensão da string 1 (registrador 30004)
            pv_addrs = [(30004, "voltage")]

            pv_voltages = []
            for i, (addr, _) in enumerate(pv_addrs):
                regs = self.read_register(addr, 1)
                if regs:
                    val = self.parse_value(regs, scale=0.1)
                    if 50 < val < 2500:  # Range típico de tensão PV
                        pv_voltages.append({"string_id": i+1, "voltage": val})

            # Criar strings PV e buscar correntes
            # GW3300-XS-30: 1 MPPT, 1 String
            # Apenas 1 entrada PV, ignorar strings 2-8 que não existem fisicamente
            pv_current_addrs = [30104]  # Apenas 1 string
            pv_currents = []
            for i, addr in enumerate(pv_current_addrs):
                regs = self.read_register(addr, 1)
                if regs:
                    val = self.parse_value(regs, scale=0.1)
                    if 0 <= val < 50:  # Range típico de corrente PV
                        pv_currents.append({"string_id": i+1, "current": val})
                        logger.info(f"PV String {i+1} Current: {val}A")

            # Configurações dos painéis (do .env)
            import os
            panel_voc = float(os.getenv('PANEL_VOC', 48.72))  # Tensão circuito aberto
            panel_vmp = float(os.getenv('PANEL_VMP', 40.59))  # Tensão max potência
            panel_count_total = int(os.getenv('PANEL_COUNT', 8))  # Total instalado

            for pv in pv_voltages:
                string_id = pv["string_id"]
                voltage = round(pv["voltage"], 1)
                # Buscar corrente correspondente
                current = 0
                for curr_data in pv_currents:
                    if curr_data["string_id"] == string_id:
                        current = round(curr_data["current"], 1)
                        break
                # Calcular potência da string
                power = round(voltage * current, 1) if current > 0 else 0

                # Calcular número de painéis ativos baseado na tensão
                # Usamos Vmp (tensão em operação) como referência
                if voltage > 50:
                    panels_active = round(voltage / panel_vmp)
                    # Limitar ao total instalado
                    panels_active = min(panels_active, panel_count_total)
                else:
                    panels_active = 0

                data["pv_strings"].append({
                    "string_id": string_id,
                    "voltage": voltage,
                    "current": current,
                    "power": power,
                    "panels_total": panel_count_total,
                    "panels_active": panels_active,
                    "panel_wattage": int(os.getenv('PANEL_WATTAGE', 610))
                })

            if pv_voltages:
                data["pv"]["pv1_voltage"] = pv_voltages[0]["voltage"]
                logger.info(f"PV Strings: {len(data['pv_strings'])}")
                if data["pv_strings"]:
                    panels_info = data["pv_strings"][0]
                    logger.info(f"Painéis: {panels_info['panels_active']}/{panels_info['panels_total']} ativos")

            # PV Total Power (30037)
            # Sanity check: se corrente é zero, potência deve ser zero (modo noite)
            has_pv_current = any(s.get("current", 0) > 0.1 for s in data["pv_strings"])

            regs = self.read_register(30037, 1)
            if regs:
                val = regs[0]
                if 100 < val < 20000:
                    # Se não há corrente mas o registrador mostra potência, ignorar (valor travado)
                    if not has_pv_current:
                        data["pv"]["total_power"] = 0
                        logger.info(f"PV Total Power ignorado (modo noite): registrador={val}W, mas corrente=0A")
                    else:
                        data["pv"]["total_power"] = val
                        logger.info(f"PV Total Power: {val}W")

            # Informações dos painéis
            data["pv"]["panel_count"] = panel_count_total
            data["pv"]["panel_wattage"] = int(os.getenv('PANEL_WATTAGE', 610))
            data["pv"]["system_wattage"] = panel_count_total * int(os.getenv('PANEL_WATTAGE', 610))

            # === GRID DADOS ===
            # Grid Voltage (30101)
            regs = self.read_register(30101, 1)
            if regs:
                val = self.parse_value(regs, scale=0.1)
                if 100 < val < 300:
                    data["grid"]["voltage"] = val
                    logger.info(f"Grid Voltage: {val}V")

            # Grid Current (30121)
            regs = self.read_register(30121, 1)
            if regs:
                val = self.parse_value(regs, scale=0.1)
                if 0 < val < 100:
                    data["grid"]["current"] = val
                    logger.info(f"Grid Current: {val}A")

            # Grid Frequency (30064) - testar também 30100, 30124
            for freq_addr in [30064, 30100, 30124]:
                regs = self.read_register(freq_addr, 1)
                if regs:
                    val = regs[0]
                    # Testar diferentes escalas
                    if 4500 <= val <= 6500:  # Escala 0.01
                        data["grid"]["frequency"] = val * 0.01
                    elif 450 <= val <= 650:   # Escala 0.1
                        data["grid"]["frequency"] = val * 0.1
                    elif 45 <= val <= 65:     # Sem escala
                        data["grid"]["frequency"] = val
                    if data["grid"].get("frequency"):
                        logger.info(f"Grid Frequency: {data['grid']['frequency']}Hz")
                        break

            # === POTÊNCIA ===
            # Output Power (30163)
            regs = self.read_register(30163, 1)
            if regs:
                val = regs[0]
                if 0 < val < 10000:
                    data["power"]["output"] = val
                    logger.info(f"Output Power: {val}W")

            # Power Factor (30139) - scale 1000
            try:
                regs = self.read_register(30139, 1)
                if regs:
                    val = regs[0]
                    if 0 < val <= 1000:
                        pf = val / 1000
                        if 0 <= pf <= 1:
                            data["grid"]["power_factor"] = round(pf, 3)
                            logger.info(f"Power Factor: {pf}")
            except Exception as e:
                logger.debug(f"PF não disponível: {e}")

            # Active/Reactive/Apparent Power
            output = data["power"].get("output", 0)
            data["power"]["active"] = output
            pf = data["grid"].get("power_factor", 0.999)

            # Calcular potência aparente usando P e PF: S = P / PF
            if pf > 0:
                apparent_power = output / pf
                data["power"]["apparent"] = round(apparent_power, 1)
            else:
                apparent_power = output
                data["power"]["apparent"] = output
            logger.info(f"Apparent Power (calculated): {data['power']['apparent']}VA")

            # Calcular potência reativa usando: Q = √(S² - P²)
            # ou Q = P * tan(acos(PF))
            import math
            if pf > 0 and pf <= 1:
                # Ângulo phi = arccos(PF)
                phi = math.acos(pf)
                reactive_power = output * math.tan(phi)
                data["power"]["reactive"] = round(reactive_power, 1)
            else:
                data["power"]["reactive"] = 0
            logger.info(f"Reactive Power (calculated): {data['power']['reactive']}VAR")

            # === TEMPERATURA ===
            # Temperatura do Inversor (30062)
            regs = self.read_register(30062, 1)
            if regs:
                val = self.parse_value(regs, scale=0.1)
                if -20 < val < 100:
                    data["temperature"]["inverter"] = val
                    logger.info(f"Inverter Temp: {val}°C")

            # Temperatura do Dissipador (30142) - escala 10
            try:
                regs = self.read_register(30142, 1)
                if regs:
                    val = self.parse_value(regs, scale=0.1)
                    if -20 < val < 150:
                        data["temperature"]["heatsink"] = val
                        logger.info(f"Heatsink Temp: {val}°C")
            except Exception as e:
                logger.debug(f"Heatsink temp não disponível: {e}")

            # === ENERGIA ===
            # Daily Energy (30144) - U16, escala 0.1
            regs = self.read_register(30144, 1)
            if regs:
                val = self.parse_value(regs, scale=0.1)
                # Validar valor (não pode ser 6553.5 que é overflow de U16)
                if 0 <= val < 1000:
                    data["energy"]["daily"] = val
                    logger.info(f"Daily Energy: {val}kWh")
                elif val >= 6553:
                    logger.warning(f"Daily Energy overflow detectado: {val}, ignorando")

            # Total Energy (30145) - U32, escala 0.1
            regs = self.read_register(30145, 2)
            if regs:
                val = self.parse_value(regs, scale=0.1)
                if val >= 0:
                    data["energy"]["total"] = val
                    logger.info(f"Total Energy: {val}kWh")

            # === DIAGNÓSTICOS ===
            # Operation Hours (788) - U32, 2 registradores
            try:
                regs = self.read_register(788, 2)
                if regs:
                    val = self.parse_value(regs, scale=1.0)
                    if val >= 0:
                        data["diagnostics"]["operation_hours"] = int(val)
                        logger.info(f"Operation Hours: {val}h")
                else:
                    # Tentar registrador alternativo 30147
                    regs = self.read_register(30147, 2)
                    if regs:
                        val = self.parse_value(regs, scale=1.0)
                        if val >= 0:
                            data["diagnostics"]["operation_hours"] = int(val)
                            logger.info(f"Operation Hours (alt): {val}h")
            except Exception as e:
                logger.debug(f"Operation hours não disponível: {e}")
                data["diagnostics"]["operation_hours"] = 0

            # Work Mode - inferir da potência PV
            if data["energy"].get("daily", 0) > 0 or data["pv"].get("total_power", 0) > 0:
                data["status"]["work_mode"] = "Normal"
            else:
                data["status"]["work_mode"] = "Espera"

            data["connected"] = True
            logger.info(f"Dados: PV={data['pv']['total_power']}W, "
                       f"Grid={data['grid'].get('voltage', 0)}V, "
                       f"Power={data['power']['output']}W, "
                       f"Temp={data['temperature'].get('inverter', 0)}°C")

        except Exception as e:
            logger.error(f"Erro ao ler dados: {e}")
            data["error"] = str(e)
        finally:
            self.disconnect()

        return data


# Fallback: usar a biblioteca goodwe se disponível
async def read_inverter_goodwe_lib() -> Dict[str, Any]:
    """Lê dados usando a biblioteca goodwe (fallback)"""
    import os
    inverter_ip = os.getenv('INVERTER_IP', '127.0.0.1')

    # Tentar primeiro com goodwe (discovery automático de registradores)
    # Com retry automático pois o inversor pode estar ocupado
    inverter = None
    for attempt in range(3):
        try:
            import goodwe
            logger.info(f"Tentando conectar via goodwe lib ao IP: {inverter_ip} (tentativa {attempt+1}/3)")
            # Aguardar antes das tentativas subsequentes
            if attempt > 0:
                await asyncio.sleep(5)
            inverter = await asyncio.wait_for(
                goodwe.connect(inverter_ip, family="DT"),
                timeout=15
            )
            logger.info("✅ Conectado via goodwe!")
            break
        except asyncio.TimeoutError:
            logger.warning(f"⏱️ Timeout na tentativa {attempt+1}")
        except Exception as e:
            logger.warning(f"❌ Erro na tentativa {attempt+1}: {e}")

    if inverter is None:
        logger.error("Não foi possível conectar via goodwe após 3 tentativas, tentando fallback...")
        # Fallback para pymodbus direto
        try:
            reader = InverterReader()
            return await reader.read_all_data()
        except Exception as e2:
            logger.error(f"pymodbus fallback também falhou: {e2}")
            return {"timestamp": now_brazil().isoformat(), "connected": False, "error": str(e2)}

    # Processar dados do inversor
    try:
        runtime_data = await inverter.read_runtime_data()
        logger.info(f"Goodwe lib - Dados obtidos: e_day={runtime_data.get('e_day', 'N/A')}, e_total={runtime_data.get('e_total', 'N/A')}")

        data = {
            "timestamp": now_brazil().isoformat(),
            "connected": True,
            "pv": {},
            "pv_strings": [],
            "grid": {},
            "power": {},
            "meter": {},
            "temperature": {},
            "status": {},
            "energy": {},
            "diagnostics": {}
        }

        work_mode_set = False

        sensor_count = 0
        for sensor in inverter.sensors():
            if sensor.id_ in runtime_data:
                val = runtime_data[sensor.id_]
                name = sensor.name.lower()
                sensor_count += 1

                # Geração de energia do inversor (e_day, e_total) - VER PRIMEIRO pois contém "pv" no nome
                if sensor.id_ == "e_day":
                    data["energy"]["daily"] = val
                    logger.info(f"Geração hoje: {val} kWh")
                elif sensor.id_ == "e_total":
                    data["energy"]["total"] = val
                    logger.info(f"Geração total: {val} kWh")
                elif "pv" in name:
                    if "voltage" in name:
                        data["pv"]["pv1_voltage"] = val
                    elif "current" in name:
                        data["pv"]["pv1_current"] = val
                    elif "power" in name:
                        data["pv"]["total_power"] = val
                # Dados do Grid (vgrid1, igrid1, fgrid1, etc)
                elif sensor.id_.startswith("vgrid"):
                    if "voltage" not in data["grid"]:
                        data["grid"]["voltage"] = val
                        logger.info(f"Grid Voltage: {val}V")
                elif sensor.id_.startswith("igrid"):
                    if "current" not in data["grid"]:
                        data["grid"]["current"] = val
                        logger.info(f"Grid Current: {val}A")
                elif sensor.id_.startswith("fgrid"):
                    if "frequency" not in data["grid"]:
                        data["grid"]["frequency"] = val
                        logger.info(f"Grid Frequency: {val}Hz")
                elif sensor.id_ == "power_factor":
                    data["grid"]["power_factor"] = val
                    logger.info(f"Power Factor: {val}")
                # Dados de Potência (active, reactive, apparent)
                elif sensor.id_ == "total_inverter_power":
                    data["power"]["active"] = val
                    logger.info(f"Active Power: {val}W")
                elif sensor.id_ == "reactive_power":
                    data["power"]["reactive"] = val
                    logger.info(f"Reactive Power: {val}VAR")
                elif sensor.id_ == "apparent_power":
                    data["power"]["apparent"] = val
                    logger.info(f"Apparent Power: {val}VA")
                # Smart Meter / Medidor Bidirecional
                elif sensor.id_ == "meter_e_total_exp":
                    data["energy"]["exported_total"] = val
                    logger.info(f"Smart Meter - Exportado total: {val} kWh")
                elif sensor.id_ == "meter_e_total_imp":
                    data["energy"]["imported_total"] = val
                    logger.info(f"Smart Meter - Importado total: {val} kWh")
                elif sensor.id_ == "meter_active_power":
                    data["meter"]["active_power"] = val
                elif sensor.id_ == "meter_comm_label":
                    data["meter"]["communication_status"] = val
                    if val:
                        logger.info(f"Smart Meter - Status comunicação: {val}")
                elif sensor.id_ == "h_total":
                    data["diagnostics"]["operation_hours"] = val
                    logger.info(f"Operation Hours: {val}h")
                elif "temp" in name:
                    if "inverter" in name:
                        data["temperature"]["inverter"] = val
                    elif "heatsink" in name:
                        data["temperature"]["heatsink"] = val
                elif "work" in name or "operation" in name:
                    if "work_mode" in name or "operation_mode" in name or ("mode" in name and "work" in name):
                        # Traduzir nomes de modos do inglês para português
                        mode_translations = {
                            "Standby": "Espera",
                            "Stand by": "Espera",
                            "Wait": "Espera",
                            "Wait Mode": "Espera",
                            "Waiting": "Espera",
                            "Normal": "Normal",
                            "On-grid": "Normal",
                            "On Grid": "Normal",
                            "Fault": "Falha",
                            "Off": "Desligado",
                            "Off-grid": "EPS",
                            "Off Grid": "EPS",
                            "Check": "Verificação",
                            "Check Mode": "Verificação",
                            "Self-Check": "Verificação",
                            "Self Check": "Verificação",
                            "Update": "Atualizando",
                            "Updating": "Atualizando",
                            "Upgrade": "Atualizando",
                            "EPS": "EPS",
                            "DRM": "DRM",
                            "Self-Test": "Auto-Teste",
                            "Self Test": "Auto-Teste"
                        }
                        mode_value = str(val) if val else "Normal"
                        data["status"]["work_mode"] = mode_translations.get(mode_value, mode_value)
                        work_mode_set = True
                elif "error" in name or "fault" in name or "alarm" in name:
                    if "code" in name or "num" in name:
                        data["status"]["error_code"] = int(val) if val else 0
                elif "energy" in name:
                    if "day" in name or "daily" in name:
                        data["energy"]["daily"] = val
                    elif "total" in name:
                        data["energy"]["total"] = val

        # Extrair dados das strings PV individuais
        pv_strings_data = {}
        for sensor in inverter.sensors():
            if sensor.id_ in runtime_data:
                sensor_id = sensor.id_
                # Extrair vpvx e ipvx usando o ID do sensor (vpv1, ipv1, etc)
                if sensor_id.startswith("vpv"):
                    try:
                        string_num = int(sensor_id.replace("vpv", "").strip())
                        if string_num not in pv_strings_data:
                            pv_strings_data[string_num] = {}
                        pv_strings_data[string_num]["voltage"] = runtime_data[sensor_id]
                    except:
                        pass
                elif sensor_id.startswith("ipv"):
                    try:
                        string_num = int(sensor_id.replace("ipv", "").strip())
                        if string_num not in pv_strings_data:
                            pv_strings_data[string_num] = {}
                        pv_strings_data[string_num]["current"] = runtime_data[sensor_id]
                    except:
                        pass

        # Montar array de strings PV
        for string_id, values in sorted(pv_strings_data.items()):
            voltage = values.get("voltage", 0)
            current = values.get("current", 0)
            power = voltage * current if voltage and current else 0
            data["pv_strings"].append({
                "string_id": string_id,
                "voltage": voltage,
                "current": current,
                "power": power
            })
            logger.info(f"PV String {string_id}: V={voltage}V, I={current}A, P={power}W")

        # Fallback para work_mode se não foi definido
        if not work_mode_set or not data["status"].get("work_mode"):
            # Tentar encontrar nos sensores novamente
            for sensor in inverter.sensors():
                if sensor.id_ in runtime_data:
                    if "work" in sensor.name.lower() and "mode" in sensor.name.lower():
                        val = str(runtime_data[sensor.id_])
                        # Traduzir
                        mode_translations = {
                            "Standby": "Espera",
                            "Stand by": "Espera",
                            "Wait": "Espera",
                            "Wait Mode": "Espera",
                            "Waiting": "Espera",
                            "Normal": "Normal",
                            "On-grid": "Normal",
                            "On Grid": "Normal",
                            "Fault": "Falha",
                            "Off": "Desligado",
                            "Off-grid": "EPS",
                            "Off Grid": "EPS",
                            "Check": "Verificação",
                            "Check Mode": "Verificação",
                            "Self-Check": "Verificação",
                            "Self Check": "Verificação",
                            "Update": "Atualizando",
                            "Updating": "Atualizando",
                            "Upgrade": "Atualizando",
                            "EPS": "EPS",
                            "DRM": "DRM",
                            "Self-Test": "Auto-Teste",
                            "Self Test": "Auto-Teste"
                        }
                        data["status"]["work_mode"] = mode_translations.get(val, val)
                        break
            else:
                # Se ainda não temos work_mode, assumir Normal se há geração
                if data["energy"].get("daily", 0) > 0 or data["pv"].get("total_power", 0) > 0:
                    data["status"]["work_mode"] = "Normal"
                else:
                    data["status"]["work_mode"] = "Espera"

        return data

    except Exception as e:
        logger.error(f"Erro com biblioteca goodwe: {e}")
        # Fallback para pymodbus
        logger.info("Tentando fallback com pymodbus...")
        try:
            reader = InverterReader()
            return await reader.read_all_data()
        except Exception as e2:
            logger.error(f"pymodbus também falhou: {e2}")
        return {"timestamp": now_brazil().isoformat(), "connected": False, "error": str(e)}
