import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  AreaChart, Area
} from 'recharts';
import {
  ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight,
  Clock, Calendar, Activity, RotateCcw
} from 'lucide-react';

// Hook personalizado para buscar histórico com offset
function useHistoryWithOffset(minutes = 60, offsetMinutes = 0) {
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const fetchHistory = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      // Calcula o timestamp de início baseado no offset
      const endTime = new Date();
      endTime.setMinutes(endTime.getMinutes() - offsetMinutes);
      const startTime = new Date(endTime);
      startTime.setMinutes(startTime.getMinutes() - minutes);

      const response = await fetch(`/api/history?minutes=${minutes}&offset=${offsetMinutes}`);
      const result = await response.json();

      if (result.data) {
        setHistory(result.data);
      } else {
        setHistory([]);
      }
    } catch (e) {
      console.error('Erro ao buscar histórico:', e);
      setError(e.message);
      setHistory([]);
    }
    setLoading(false);
  }, [minutes, offsetMinutes]);

  useEffect(() => {
    fetchHistory();
    // Atualiza a cada minuto se estiver no tempo real (offset = 0)
    const interval = offsetMinutes === 0 ? setInterval(fetchHistory, 60000) : null;
    return () => interval && clearInterval(interval);
  }, [fetchHistory, offsetMinutes]);

  return { history, loading, error, refresh: fetchHistory };
}

const TimeSeriesChart = ({ title = "Potência em Tempo Real", color = "solar" }) => {
  // Estado para controle de navegação temporal
  const [windowMinutes, setWindowMinutes] = useState(60); // Janela de visualização (1h padrão)
  const [offsetMinutes, setOffsetMinutes] = useState(0); // Offset em relação ao tempo atual

  const { history, loading, refresh } = useHistoryWithOffset(windowMinutes, offsetMinutes);

  // Calcula o período exibido
  const timeRange = useMemo(() => {
    const end = new Date();
    end.setMinutes(end.getMinutes() - offsetMinutes);
    const start = new Date(end);
    start.setMinutes(start.getMinutes() - windowMinutes);

    return {
      start: start.toLocaleString('pt-BR', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }),
      end: end.toLocaleString('pt-BR', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }),
      isRealTime: offsetMinutes === 0
    };
  }, [windowMinutes, offsetMinutes]);

  // Formata dados para o gráfico
  const chartData = useMemo(() => {
    if (!history.length) return [];
    return history.map((item) => ({
      time: new Date(item.timestamp).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }),
      pv: item.pv?.total_power || 0,
      output: Math.abs(item.power?.output || 0),
      timestamp: item.timestamp
    }));
  }, [history]);

  // Navegação temporal
  const navigateBackward = () => {
    setOffsetMinutes(prev => prev + windowMinutes / 2);
  };

  const navigateForward = () => {
    setOffsetMinutes(prev => Math.max(0, prev - windowMinutes / 2));
  };

  const navigateToStart = () => {
    // Calcula o offset máximo baseado nos dados disponíveis
    // Assumindo que temos 7 dias de histórico
    setOffsetMinutes(7 * 24 * 60); // 7 dias atrás
  };

  const navigateToEnd = () => {
    setOffsetMinutes(0);
  };

  const changeWindowSize = (minutes) => {
    setWindowMinutes(minutes);
    // Ajusta o offset para manter a posição relativa
    // Se estiver vendo dados antigos, mantém a proporção
  };

  const presets = [
    { label: '1h', minutes: 60 },
    { label: '6h', minutes: 360 },
    { label: '24h', minutes: 1440 },
    { label: '7d', minutes: 10080 }
  ];

  const colorClasses = {
    solar: {
      primary: '#facc15',
      secondary: '#8b5cf6',
      gradient: ['#facc15', '#8b5cf6']
    },
    grid: {
      primary: '#3b82f6',
      secondary: '#10b981',
      gradient: ['#3b82f6', '#10b981']
    }
  };

  const colors = colorClasses[color] || colorClasses.solar;

  return (
    <div className="card-highlight lg:col-span-2">
      {/* Header com controles de navegação */}
      <div className="flex flex-col gap-4 mb-6">
        {/* Título e legenda */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Activity className="text-solar-400" size={24} />
            <h3 className="text-lg font-semibold text-white">{title}</h3>
            {!timeRange.isRealTime && (
              <span className="px-2 py-1 text-xs bg-amber-500/20 text-amber-400 rounded-full border border-amber-500/30">
                Histórico
              </span>
            )}
          </div>
          <div className="flex items-center gap-4">
            <div className="flex items-center gap-2">
              <div className="w-3 h-3 rounded-full" style={{ backgroundColor: colors.primary }} />
              <span className="text-sm text-slate-400">PV</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-3 h-3 rounded-full" style={{ backgroundColor: colors.secondary }} />
              <span className="text-sm text-slate-400">Saída</span>
            </div>
          </div>
        </div>

        {/* Período exibido */}
        <div className="flex items-center justify-center py-2 px-4 bg-slate-800/50 rounded-xl border border-slate-700/50">
          <Calendar size={16} className="text-slate-400 mr-2" />
          <span className="text-sm text-slate-300">
            {timeRange.start} <span className="text-slate-500">→</span> {timeRange.end}
          </span>
          {timeRange.isRealTime && (
            <span className="ml-2 px-2 py-0.5 text-[10px] bg-emerald-500/20 text-emerald-400 rounded-full border border-emerald-500/30">
              TEMPO REAL
            </span>
          )}
        </div>

        {/* Controles de navegação */}
        <div className="flex items-center justify-between gap-4">
          {/* Botões de preset de tempo */}
          <div className="flex items-center gap-2">
            <Clock size={16} className="text-slate-400" />
            <div className="flex gap-1">
              {presets.map((preset) => (
                <button
                  key={preset.minutes}
                  onClick={() => changeWindowSize(preset.minutes)}
                  className={`px-3 py-1.5 text-xs font-medium rounded-lg transition-all ${
                    windowMinutes === preset.minutes
                      ? 'bg-solar-500 text-white'
                      : 'bg-slate-800 text-slate-400 hover:bg-slate-700 hover:text-white'
                  }`}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          {/* Botões de navegação (setas) */}
          <div className="flex items-center gap-1">
            {/* Voltar ao início */}
            <button
              onClick={navigateToStart}
              disabled={offsetMinutes >= 7 * 24 * 60}
              className="p-2 rounded-lg bg-slate-800 text-slate-400 hover:bg-slate-700 hover:text-white disabled:opacity-30 disabled:cursor-not-allowed transition-all"
              title="Ir para o início do histórico (7 dias atrás)"
            >
              <ChevronsLeft size={18} />
            </button>

            {/* Voltar */}
            <button
              onClick={navigateBackward}
              className="p-2 rounded-lg bg-slate-800 text-slate-400 hover:bg-slate-700 hover:text-white transition-all"
              title="Voltar no tempo"
            >
              <ChevronLeft size={18} />
            </button>

            {/* Tempo Real / Atualizar */}
            <button
              onClick={navigateToEnd}
              className={`px-3 py-2 rounded-lg text-sm font-medium transition-all flex items-center gap-1 ${
                timeRange.isRealTime
                  ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                  : 'bg-slate-800 text-slate-400 hover:bg-slate-700 hover:text-white'
              }`}
              title="Voltar para tempo real"
            >
              <RotateCcw size={14} />
              Agora
            </button>

            {/* Avançar */}
            <button
              onClick={navigateForward}
              disabled={offsetMinutes === 0}
              className="p-2 rounded-lg bg-slate-800 text-slate-400 hover:bg-slate-700 hover:text-white disabled:opacity-30 disabled:cursor-not-allowed transition-all"
              title="Avançar no tempo"
            >
              <ChevronRight size={18} />
            </button>

            {/* Ir para o fim */}
            <button
              onClick={navigateToEnd}
              disabled={offsetMinutes === 0}
              className="p-2 rounded-lg bg-slate-800 text-slate-400 hover:bg-slate-700 hover:text-white disabled:opacity-30 disabled:cursor-not-allowed transition-all"
              title="Ir para o momento atual"
            >
              <ChevronsRight size={18} />
            </button>
          </div>
        </div>
      </div>

      {/* Gráfico */}
      <div className="h-80">
        {loading ? (
          <div className="h-full flex items-center justify-center text-slate-400">
            <div className="animate-spin mr-2">
              <RotateCcw size={20} />
            </div>
            Carregando dados...
          </div>
        ) : chartData.length === 0 ? (
          <div className="h-full flex items-center justify-center text-slate-500">
            <div className="text-center">
              <Activity size={48} className="mx-auto mb-4 opacity-30" />
              <p>Sem dados para o período selecionado</p>
              <p className="text-sm mt-2">Tente um período diferente ou volte para o tempo real</p>
            </div>
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={chartData}>
              <defs>
                <linearGradient id="colorPv" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={colors.primary} stopOpacity={0.3} />
                  <stop offset="95%" stopColor={colors.primary} stopOpacity={0} />
                </linearGradient>
                <linearGradient id="colorOutput" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={colors.secondary} stopOpacity={0.3} />
                  <stop offset="95%" stopColor={colors.secondary} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis
                dataKey="time"
                stroke="#64748b"
                tick={{ fill: '#64748b', fontSize: 12 }}
              />
              <YAxis
                stroke="#64748b"
                tick={{ fill: '#64748b', fontSize: 12 }}
                unit=" W"
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: 'rgba(15, 23, 42, 0.95)',
                  border: '1px solid rgba(71, 85, 105, 0.5)',
                  borderRadius: '12px',
                  padding: '12px'
                }}
                labelFormatter={(label) => `Hora: ${label}`}
                formatter={(value, name) => [
                  `${value.toLocaleString()} W`,
                  name === 'pv' ? 'Potência PV' : 'Potência Saída'
                ]}
              />
              <Area
                type="monotone"
                dataKey="pv"
                stroke={colors.primary}
                strokeWidth={2}
                fillOpacity={1}
                fill="url(#colorPv)"
                name="pv"
              />
              <Area
                type="monotone"
                dataKey="output"
                stroke={colors.secondary}
                strokeWidth={2}
                fillOpacity={1}
                fill="url(#colorOutput)"
                name="output"
              />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>

      {/* Info adicional */}
      <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
        <div className="flex items-center gap-2">
          <span className="px-2 py-1 bg-slate-800 rounded">
            {chartData.length} pontos
          </span>
          <span className="px-2 py-1 bg-slate-800 rounded">
            Janela: {windowMinutes >= 1440 ? `${(windowMinutes / 1440).toFixed(1)} dias` : `${(windowMinutes / 60).toFixed(0)} horas`}
          </span>
        </div>
        <div>
          {timeRange.isRealTime ? (
            <span className="text-emerald-400">● Atualizando automaticamente</span>
          ) : (
            <span className="text-amber-400">● Modo histórico (clique em "Agora" para voltar)</span>
          )}
        </div>
      </div>
    </div>
  );
};

export default TimeSeriesChart;
