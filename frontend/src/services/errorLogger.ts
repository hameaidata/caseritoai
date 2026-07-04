import AsyncStorage from '@react-native-async-storage/async-storage';

const KEY = 'caseritoai_error_logs';
const MAX_LOGS = 50;

export interface ErrorLog {
  id: string;
  fecha: string;
  contexto: string;
  mensaje: string;
  stack?: string;
}

export const errorLogger = {
  async log(error: any, contexto: string): Promise<void> {
    try {
      const logs = await errorLogger.getLogs();
      const nuevo: ErrorLog = {
        id: Date.now().toString(),
        fecha: new Date().toISOString(),
        contexto,
        mensaje: error?.message || String(error),
        stack: error?.stack?.slice(0, 300),
      };
      const actualizados = [nuevo, ...logs].slice(0, MAX_LOGS);
      await AsyncStorage.setItem(KEY, JSON.stringify(actualizados));
    } catch {}
  },

  async getLogs(): Promise<ErrorLog[]> {
    try {
      const raw = await AsyncStorage.getItem(KEY);
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  },

  async clear(): Promise<void> {
    await AsyncStorage.removeItem(KEY);
  },

  async getTextoCompleto(): Promise<string> {
    const logs = await errorLogger.getLogs();
    if (!logs.length) return 'Sin errores registrados.';
    return logs.map(l =>
      `[${l.fecha}] ${l.contexto}\n${l.mensaje}${l.stack ? '\n' + l.stack : ''}`
    ).join('\n\n---\n\n');
  },
};
