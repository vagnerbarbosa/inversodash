"""
Configuração de testes pytest
"""
import pytest
import sys
sys.path.insert(0, '/app')

# Fixtures comuns podem ser adicionados aqui

@pytest.fixture
def mock_modbus_client():
    """Fixture para mock de cliente Modbus"""
    from unittest.mock import MagicMock
    client = MagicMock()
    client.connect.return_value = True
    return client


@pytest.fixture
def sample_inverter_data():
    """Fixture com dados de exemplo do inversor"""
    return {
        "timestamp": "2026-07-05T15:00:00",
        "connected": True,
        "pv": {
            "total_power": 3500,
            "pv1_voltage": 350.5
        },
        "pv_strings": [
            {
                "string_id": 1,
                "voltage": 350.5,
                "current": 10.0,
                "power": 3505.0
            }
        ],
        "grid": {
            "voltage": 220.0,
            "current": 15.9,
            "frequency": 60.0,
            "power_factor": 0.99
        },
        "power": {
            "output": 3500,
            "active": 3500,
            "reactive": 350.0,
            "apparent": 3535.0
        },
        "temperature": {
            "inverter": 45.0,
            "heatsink": 55.0
        },
        "status": {
            "work_mode": "Normal"
        },
        "energy": {
            "daily": 18.5,
            "total": 230.0
        },
        "diagnostics": {
            "operation_hours": 138
        }
    }
