"""
Testes de integração para a API FastAPI
"""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import Mock, patch
import sys
sys.path.insert(0, '/app')

# Importar app após mockar dependências
from main import app, current_data, historical_data

client = TestClient(app)


class TestAPIEndpoints:
    """Testes para endpoints da API"""

    def test_health_check(self):
        """Testa endpoint de health check"""
        # Act
        response = client.get("/health")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "timestamp" in data
        assert "version" in data

    def test_get_status(self):
        """Testa endpoint de status"""
        # Act
        response = client.get("/api/status")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert "timestamp" in data
        assert "connected" in data
        assert "pv" in data
        assert "energy" in data

    def test_get_history_default(self):
        """Testa endpoint de histórico com parâmetros padrão"""
        # Act
        response = client.get("/api/history")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert "count" in data
        assert "data" in data
        assert isinstance(data["data"], list)

    def test_get_history_with_minutes(self):
        """Testa endpoint de histórico com parâmetro minutes"""
        # Act
        response = client.get("/api/history?minutes=30")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert "count" in data

    def test_get_history_invalid_minutes(self):
        """Testa endpoint de histórico com minutes inválido"""
        # Act
        response = client.get("/api/history?minutes=0")

        # Assert - deve retornar erro de validação
        assert response.status_code == 422

    def test_get_stats(self):
        """Testa endpoint de estatísticas"""
        # Act
        response = client.get("/api/stats")

        # Assert
        assert response.status_code == 200

    def test_get_energy_stats_day(self):
        """Testa endpoint de estatísticas de energia (day)"""
        # Act
        response = client.get("/api/stats/energy?period=day")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert "period" in data
        assert "current" in data
        assert data["period"] == "day"

    def test_get_energy_stats_week(self):
        """Testa endpoint de estatísticas de energia (week)"""
        # Act
        response = client.get("/api/stats/energy?period=week")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data["period"] == "week"

    def test_get_energy_stats_month(self):
        """Testa endpoint de estatísticas de energia (month)"""
        # Act
        response = client.get("/api/stats/energy?period=month")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data["period"] == "month"

    def test_get_energy_stats_year(self):
        """Testa endpoint de estatísticas de energia (year)"""
        # Act
        response = client.get("/api/stats/energy?period=year")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data["period"] == "year"

    def test_get_energy_stats_invalid_period(self):
        """Testa endpoint com período inválido"""
        # Act
        response = client.get("/api/stats/energy?period=invalid")

        # Assert - deve retornar erro de validação
        assert response.status_code == 422

    def test_get_economy(self):
        """Testa endpoint de economia"""
        # Act
        response = client.get("/api/economy")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert "tarifa_atual" in data
        assert "daily" in data
        assert "monthly" in data
        assert "total" in data
        assert "payback" in data

    def test_get_economy_config(self):
        """Testa endpoint de configuração de economia"""
        # Act
        response = client.get("/api/economy/config")

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert "tarifa_kwh" in data
        assert "bandeira" in data

    def test_update_economy_config_valid(self):
        """Testa atualização de configuração com dados válidos"""
        # Arrange
        payload = {
            "tarifa_kwh": 0.80,
            "bandeira": "verde"
        }

        # Act
        response = client.post("/api/economy/config", json=payload)

        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    def test_update_economy_config_invalid_tarifa(self):
        """Testa atualização com tarifa inválida"""
        # Arrange
        payload = {
            "tarifa_kwh": -1.0
        }

        # Act
        response = client.post("/api/economy/config", json=payload)

        # Assert
        assert response.status_code == 422

    def test_update_economy_config_invalid_bandeira(self):
        """Testa atualização com bandeira inválida"""
        # Arrange
        payload = {
            "bandeira": "invalid"
        }

        # Act
        response = client.post("/api/economy/config", json=payload)

        # Assert
        assert response.status_code == 422


class TestInputValidation:
    """Testes para validação de entrada"""

    def test_energy_stats_boundary_minutes(self):
        """Testa limites do parâmetro minutes"""
        # Teste valor mínimo válido
        response = client.get("/api/history?minutes=1")
        assert response.status_code == 200

        # Teste valor máximo válido
        response = client.get("/api/history?minutes=10080")
        assert response.status_code == 200

    def test_date_format_validation(self):
        """Testa validação de formato de data"""
        # Arrange
        payload = {
            "data_instalacao": "2024-01-15"  # Formato correto
        }

        # Act
        response = client.post("/api/economy/config", json=payload)

        # Assert
        assert response.status_code == 200

        # Teste com formato inválido
        payload = {
            "data_instalacao": "15-01-2024"  # Formato incorreto
        }
        response = client.post("/api/economy/config", json=payload)
        assert response.status_code == 422


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
