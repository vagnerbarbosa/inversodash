import React from 'react';
import { Zap, Home, ArrowUp, ArrowDown, Activity, Sun, Moon } from 'lucide-react';

const PowerBalance = ({ data }) => {
  // Extrair dados
  const pvPower = data?.pv?.total_power || 0;
  const outputPower = data?.power?.output || 0;

  // Calcular consumo local estimado
  // Se output é positivo: consumo = geração - injeção
  // Se output é negativo: consumo = geração + |injeção|
  const localConsumption = outputPower >= 0
    ? pvPower - outputPower
    : pvPower + Math.abs(outputPower);

  // Determinar status
  const isExporting = outputPower > 0;
  const isImporting = outputPower < 0;
  const isBalanced = outputPower === 0;

  // Calcular porcentagens para o gauge
  const totalFlow = pvPower + Math.abs(outputPower);
  const consumptionPercent = totalFlow > 0 ? (localConsumption / totalFlow) * 100 : 0;
  const exportPercent = totalFlow > 0 ? (Math.max(0, outputPower) / totalFlow) * 100 : 0;

  // Texto do status
  const getStatusText = () => {
    if (pvPower === 0) return { text: 'Modo Noite', color: 'text-slate-400', bg: 'bg-slate-500', icon: 'moon' };
    if (isExporting) return { text: 'Devolvendo à Rede', color: 'text-emerald-400', bg: 'bg-emerald-500', icon: 'arrow-up' };
    if (isImporting) return { text: 'Consumindo da Rede', color: 'text-amber-400', bg: 'bg-amber-500', icon: 'arrow-down' };
    return { text: 'Equilibrado', color: 'text-blue-400', bg: 'bg-blue-500', icon: 'balance' };
  };

  const status = getStatusText();

  return (
    <div className="card-highlight lg:col-span-2">
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <Activity className="text-solar-400" size={24} />
          <h3 className="text-lg font-semibold text-white">Balanço de Energia</h3>
        </div>
        <div className={`flex items-center gap-2 px-3 py-1 rounded-full bg-slate-800/50 border border-slate-700/50 ${status.color}`}>
          {status.icon === 'moon' ? <Moon size={16} /> :
           status.icon === 'arrow-up' ? <ArrowUp size={16} /> :
           status.icon === 'arrow-down' ? <ArrowDown size={16} /> :
           <Activity size={16} />}
          <span className="text-sm font-medium">{status.text}</span>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
        {/* Geração Solar */}
        <div className="bg-gradient-to-br from-solar-500/20 to-solar-600/10 border border-solar-500/30 rounded-xl p-4">
          <div className="flex items-center gap-2 mb-2">
            <Sun className="text-solar-400" size={20} />
            <span className="text-sm text-slate-400">Geração Solar</span>
          </div>
          <div className="text-2xl font-bold text-white">
            {pvPower.toLocaleString()}<span className="text-sm text-slate-400 ml-1">W</span>
          </div>
          <p className="text-xs text-slate-500 mt-1">8 painéis Hanersun 610W</p>
        </div>

        {/* Consumo Local */}
        <div className={`bg-gradient-to-br ${pvPower === 0 ? 'from-slate-500/20 to-slate-600/10 border-slate-500/30' : 'from-blue-500/20 to-blue-600/10 border-blue-500/30'} border rounded-xl p-4`}>
          <div className="flex items-center gap-2 mb-2">
            <Home className={pvPower === 0 ? 'text-slate-400' : 'text-blue-400'} size={20} />
            <span className="text-sm text-slate-400">{pvPower === 0 ? 'Consumo Noturno' : 'Consumo Local'}</span>
          </div>
          <div className={`text-2xl font-bold ${pvPower === 0 ? 'text-slate-300' : 'text-white'}`}>
            {localConsumption.toLocaleString()}<span className="text-sm text-slate-400 ml-1">W</span>
          </div>
          <p className="text-xs text-slate-500 mt-1">{pvPower === 0 ? 'Após pôr do sol' : 'Estimado em tempo real'}</p>
        </div>

        {/* Troca com Rede */}
        <div className={`bg-gradient-to-br ${
          pvPower === 0 ? 'from-slate-500/20 to-slate-600/10 border-slate-500/30' :
          isExporting ? 'from-emerald-500/20 to-emerald-600/10 border-emerald-500/30' :
          isImporting ? 'from-amber-500/20 to-amber-600/10 border-amber-500/30' :
          'from-blue-500/20 to-blue-600/10 border-blue-500/30'
        } border rounded-xl p-4`}>
          <div className="flex items-center gap-2 mb-2">
            <Zap className={
              pvPower === 0 ? 'text-slate-400' :
              isExporting ? 'text-emerald-400' :
              isImporting ? 'text-amber-400' :
              'text-blue-400'
            } size={20} />
            <span className="text-sm text-slate-400">{
              pvPower === 0 ? 'Inativo' :
              isExporting ? 'Devolvendo' :
              isImporting ? 'Consumindo' :
              'Troca'
            }</span>
          </div>
          <div className={`text-2xl font-bold ${
            pvPower === 0 ? 'text-slate-400' :
            isExporting ? 'text-emerald-400' :
            isImporting ? 'text-amber-400' :
            'text-blue-400'
          }`}>
            {pvPower === 0 ? (
              '---'
            ) : (
              <>{Math.abs(outputPower).toLocaleString()}<span className="text-sm text-slate-400 ml-1">W</span></>
            )}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            {pvPower === 0 ? 'Aguardando amanhecer' :
             isExporting ? 'Créditos na conta' :
             isImporting ? 'Custo: R$ ' + ((Math.abs(outputPower) * 0.77) / 1000).toFixed(2) + '/h' :
             'Equilibrado'}
          </p>
        </div>
      </div>

      {/* Gauge Visual */}
      <div className="bg-slate-800/50 rounded-xl p-4">
        <div className="flex justify-between text-sm text-slate-400 mb-2">
          <span>Distribuição de Energia</span>
          <span>{
            pvPower === 0 ? 'Sem atividade solar' :
            isExporting ? `${Math.round((Math.abs(outputPower) / pvPower) * 100)}% devolvendo` :
            isImporting ? 'Importando da rede' :
            '100% autossuficiência'
          }</span>
        </div>

        {/* Barra de progresso composta */}
        <div className="relative h-8 bg-slate-700 rounded-full overflow-hidden">
          {pvPower === 0 ? (
            <div className="absolute inset-0 flex items-center justify-center">
              <span className="text-xs text-slate-500">🌙 Aguardando amanhecer...</span>
            </div>
          ) : (
            <>
              {/* Consumo local */}
              <div
                className="absolute left-0 top-0 h-full bg-blue-500 transition-all duration-500"
                style={{ width: `${consumptionPercent}%` }}
              >
                <div className="absolute inset-0 flex items-center justify-center">
                  {consumptionPercent > 15 && <span className="text-xs font-bold text-white">Consumo</span>}
                </div>
              </div>

              {/* Exportação */}
              {isExporting && (
                <div
                  className="absolute top-0 h-full bg-emerald-500 transition-all duration-500"
                  style={{ left: `${consumptionPercent}%`, width: `${exportPercent}%` }}
                >
                  <div className="absolute inset-0 flex items-center justify-center">
                    {exportPercent > 15 && <span className="text-xs font-bold text-white">Exportação</span>}
                  </div>
                </div>
              )}

              {/* Importação (se aplicável) */}
              {isImporting && (
                <div
                  className="absolute right-0 top-0 h-full bg-amber-500 transition-all duration-500"
                  style={{ width: `${Math.min(Math.abs(outputPower) / 10, 100)}%` }}
                >
                  <div className="absolute inset-0 flex items-center justify-center">
                    <span className="text-xs font-bold text-white">Importação</span>
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        {/* Legenda */}
        <div className="flex justify-between mt-3 text-xs">
          <div className="flex items-center gap-2">
            <div className="w-3 h-3 rounded-full bg-blue-500"></div>
            <span className="text-slate-400">Consumo Local</span>
          </div>
          <div className="flex items-center gap-2">
            <div className="w-3 h-3 rounded-full bg-emerald-500"></div>
            <span className="text-slate-400">Devolvendo</span>
          </div>
          <div className="flex items-center gap-2">
            <div className="w-3 h-3 rounded-full bg-amber-500"></div>
            <span className="text-slate-400">Consumindo Rede</span>
          </div>
        </div>
      </div>

      {/* Insight */}
      <div className="mt-4 p-3 bg-slate-800/30 rounded-xl border border-slate-700/30">
        <p className="text-sm text-slate-300">
          {pvPower === 0 ? (
            <span>🌙 <strong className="text-slate-400">Modo Noite:</strong> Sem geração solar no momento. O sistema está em modo de espera até o amanhecer. ☀️ Volta às 6h!</span>
          ) : isExporting ? (
            <span>🌟 <strong className="text-emerald-400">Excelente!</strong> Você está gerando <strong>{Math.round((pvPower / 4880) * 100)}%</strong> da capacidade do sistema e devolvendo <strong>{Math.abs(outputPower).toLocaleString()}W</strong> para a rede. Economia estimada: <strong className="text-emerald-400">R$ {((Math.abs(outputPower) * 0.77) / 1000).toFixed(2)}/hora</strong></span>
          ) : isImporting ? (
            <span>⚡ <strong className="text-amber-400">Atenção:</strong> Seu consumo ({(localConsumption + Math.abs(outputPower)).toLocaleString()}W) está acima da geração ({pvPower.toLocaleString()}W). Está consumindo <strong className="text-amber-400">{Math.abs(outputPower).toLocaleString()}W</strong> da rede.</span>
          ) : (
            <span>⚖️ <strong className="text-blue-400">Equilibrado:</strong> Sua geração solar está igual ao consumo. 100% autossuficiente neste momento!</span>
          )}
        </p>
      </div>
    </div>
  );
};

export default PowerBalance;
