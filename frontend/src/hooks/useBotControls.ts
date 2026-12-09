import { useState, useCallback } from 'react';
import { botApi } from '../api/botApi';
import type { BotProfile, StrategyMode } from '../types/bot.types';

export function useBotControls(onSuccess?: () => void) {
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const togglePause = useCallback(async (isPaused: boolean) => {
    setSubmitting(true);
    setActionError(null);
    try {
      await botApi.sendControlAction(isPaused ? 'resume' : 'pause');
      if (onSuccess) onSuccess();
    } catch (err: any) {
      setActionError(err?.message || 'Error al cambiar estado');
    } finally {
      setSubmitting(false);
    }
  }, [onSuccess]);

  const forceClose = useCallback(async () => {
    if (!window.confirm('¿Estás seguro de que deseas forzar el cierre de las posiciones activas en la siguiente iteración?')) {
      return;
    }
    setSubmitting(true);
    setActionError(null);
    try {
      await botApi.sendControlAction('force_close');
      alert('Solicitud de cierre forzado enviada con éxito.');
      if (onSuccess) onSuccess();
    } catch (err: any) {
      setActionError(err?.message || 'Error al forzar cierre');
    } finally {
      setSubmitting(false);
    }
  }, [onSuccess]);

  const changeProfile = useCallback(async (profile: BotProfile) => {
    setSubmitting(true);
    setActionError(null);
    try {
      await botApi.setProfile(profile);
      if (onSuccess) onSuccess();
    } catch (err: any) {
      setActionError(err?.message || 'Error al cambiar perfil');
    } finally {
      setSubmitting(false);
    }
  }, [onSuccess]);

  const changeStrategyMode = useCallback(async (mode: StrategyMode) => {
    setSubmitting(true);
    setActionError(null);
    try {
      await botApi.setStrategyMode(mode);
      if (onSuccess) onSuccess();
    } catch (err: any) {
      setActionError(err?.message || 'Error al cambiar estrategia');
    } finally {
      setSubmitting(false);
    }
  }, [onSuccess]);

  return { togglePause, forceClose, changeProfile, changeStrategyMode, submitting, actionError };
}
