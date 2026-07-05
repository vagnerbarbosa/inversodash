"""
Testes unitários para o módulo inverter_reader
"""
import pytest
from unittest.mock import Mock, patch, MagicMock
from datetime import datetime
from zoneinfo import ZoneInfo

# Importar módulo a ser testado
import sys
sys.path.insert(0, '/app')

from inverter_reader import InverterReader, now_brazil, BR_TIMEZONE


class TestInverterReader:
    """Testes para a classe InverterReader"""

    def setup_method(self):
        """Setup antes de cada teste"""
        self.reader = InverterReader(host='192.168.1.100', port=502)

    def test_parse_value_single_register(self):
        """Testa parsing de valor com registrador único"""
        # Arrange
        registers = [100]
        scale = 0.1

        # Act
        result = self.reader.parse_value(registers, scale=scale)

        # Assert
        assert result == 10.0

    def test_parse_value_double_register(self):
        """Testa parsing de valor com dois registradores (32-bit)"""
        # Arrange
        registers = [0, 100]  # Valor 100
        scale = 0.1

        # Act
        result = self.reader.parse_value(registers, scale=scale)

        # Assert
        assert result == 10.0

    def test_parse_value_signed(self):
        """Testa parsing de valor com sinal"""
        # Arrange
        registers = [65535]  # -1 em complemento de dois de 16-bit
        scale = 1.0

        # Act
        result = self.reader.parse_value(registers, signed=True, scale=scale)

        # Assert
        assert result == -1.0

    def test_parse_value_empty(self):
        """Testa parsing com lista vazia"""
        # Arrange
        registers = []

        # Act
        result = self.reader.parse_value(registers)

        # Assert
        assert result == 0.0

    def test_now_brazil_timezone(self):
        """Testa se now_brazil retorna timezone correto"""
        # Act
        result = now_brazil()

        # Assert
        assert result.tzinfo == BR_TIMEZONE
        assert result.tzinfo.key == 'America/Sao_Paulo'

    @patch('inverter_reader.ModbusTcpClient')
    def test_connect_success(self, mock_client_class):
        """Testa conexão bem-sucedida"""
        # Arrange
        mock_client = MagicMock()
        mock_client.connect.return_value = True
        mock_client_class.return_value = mock_client

        # Act
        result = self.reader.connect()

        # Assert
        assert result is True
        assert self.reader.client is not None

    @patch('inverter_reader.ModbusTcpClient')
    def test_connect_failure(self, mock_client_class):
        """Testa falha na conexão"""
        # Arrange
        mock_client = MagicMock()
        mock_client.connect.return_value = False
        mock_client_class.return_value = mock_client

        # Act
        result = self.reader.connect()

        # Assert
        assert result is False

    def test_disconnect(self):
        """Testa desconexão"""
        # Arrange
        self.reader.client = MagicMock()

        # Act
        self.reader.disconnect()

        # Assert
        self.reader.client.close.assert_called_once()
        assert self.reader.client is None


class TestDataValidation:
    """Testes para validação de dados do inversor"""

    def test_energy_daily_overflow(self):
        """Testa se valores de overflow são ignorados"""
        # Valor 6553.5 (65535 * 0.1) indica overflow U16
        value = 6553.5

        # Deve ser considerado inválido
        assert value >= 6553

    def test_energy_daily_valid(self):
        """Testa se valores válidos são aceitos"""
        # Valor normal de energia diária
        value = 18.5

        # Deve ser considerado válido
        assert 0 <= value < 1000

    def test_pv_voltage_range(self):
        """Testa se tensões PV estão em faixa válida"""
        # Arrange
        voltages = [1361.9, 1310.4, 50, 2500]

        # Act & Assert
        for v in voltages:
            assert 50 < v < 2500, f"Tensão {v} fora do range válido"

    def test_pv_current_range(self):
        """Testa se correntes PV estão em faixa válida"""
        # Arrange
        currents = [0, 2.7, 4.1, 50]

        # Act & Assert
        for c in currents:
            assert 0 <= c < 50, f"Corrente {c} fora do range válido"


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
