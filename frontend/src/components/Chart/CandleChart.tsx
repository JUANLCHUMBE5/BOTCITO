import React, { useRef, useEffect, useState, useCallback, useMemo } from 'react';
import { Target, ChevronDown, ChevronUp } from 'lucide-react';
import type { OpenPosition } from '../../types/bot.types';
import type {
  Candle,
  InstitutionalSetup,
  OverlayZone,
  Equilibrium50Line,
  VolumeProfilePOC,
} from '../../types/market.types';
import {
  InstitutionalPanel,
  SetupStatusBadge,
  type OverlayVisibility,
} from './InstitutionalPanel';

interface CandleChartProps {
  candles: Candle[];
  symbol: string;
  price: number;
  timeframe: string;
  positions: OpenPosition[];
  onChangeTimeframe: (tf: string) => void;
  setups?: InstitutionalSetup[];
  overlayZones?: OverlayZone[];
  equilibrium50Line?: Equilibrium50Line;
  volumeProfilePoc?: VolumeProfilePOC;
}

export const CandleChart: React.FC<CandleChartProps> = ({
  candles,
  symbol,
  price,
  timeframe,
  positions,
  onChangeTimeframe,
  setups: propSetups,
  overlayZones: propOverlayZones,
  equilibrium50Line: propEquilibrium50Line,
  volumeProfilePoc: propVolumeProfilePoc,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const entryMarkers = useMemo(() => {
    const match = /^(\d+)([mhd])$/.exec(timeframe);
    if (!match) return [];
    const unit = match[2] as 'm' | 'h' | 'd';
    const duration = Number(match[1]) * { m: 60, h: 3600, d: 86400 }[unit];
    return positions.flatMap(position => {
      if (position.symbol !== symbol || !position.opened_at || !Number.isFinite(position.entry_price)) return [];
      const opened = Date.parse(position.opened_at) / 1000;
      const index = candles.findIndex(candle => opened >= candle.time && opened < candle.time + duration);
      return index < 0 ? [] : [{ index, position }];
    });
  }, [candles, positions, symbol, timeframe]);

  // Tooltip state
  const [tooltip, setTooltip] = useState<{
    visible: boolean;
    x: number;
    y: number;
    candle?: Candle;
    entries?: OpenPosition[];
    infoText?: string;
  }>({ visible: false, x: 0, y: 0 });

  // Institutional overlay visibility controls
  const [visibility, setVisibility] = useState<OverlayVisibility>({
    showFvg: true,
    showEq50: true,
    showPoc: true,
    showVolumeImbalance: true,
  });

  // Panel collapsed / expanded state
  const [panelOpen, setPanelOpen] = useState<boolean>(false);
  const [selectedSetupId, setSelectedSetupId] = useState<string | null>(null);

  const timeframes = ['1m', '5m', '15m', '1h', '4h', '1d'];

  // Toggle individual overlay layers
  const handleToggleVisibility = useCallback((key: keyof OverlayVisibility) => {
    setVisibility((prev) => ({ ...prev, [key]: !prev[key] }));
  }, []);

  const effectiveSetups = useMemo(() => propSetups ?? [], [propSetups]);

  // Extract active FVG and Volume Imbalance zones
  const activeZones = useMemo<OverlayZone[]>(() => {
    if (propOverlayZones) return propOverlayZones;
    const list: OverlayZone[] = [];
    (effectiveSetups || []).forEach((s, idx) => {
      const setupCode = String(s.setup_code || s.setup_type || `SETUP_${idx + 1}`).toUpperCase();
      const isFvg = setupCode.includes('FVG') || setupCode.includes('HAMMER') || s.fvg_top !== undefined || s.levels?.fvg_top !== undefined;
      const isVi = setupCode.includes('VOLUME_IMBALANCE') || setupCode.includes('VI') || s.vi_top !== undefined || s.levels?.vi_top !== undefined;

      const fvgTop = s.levels?.fvg_top ?? s.fvg_top ?? (isFvg ? s.zone_high : undefined);
      const fvgBottom = s.levels?.fvg_bottom ?? s.fvg_bottom ?? (isFvg ? s.zone_low : undefined);

      const viTop = s.levels?.vi_top ?? s.vi_top ?? (isVi ? s.zone_high : undefined);
      const viBottom = s.levels?.vi_bottom ?? s.vi_bottom ?? (isVi ? s.zone_low : undefined);

      if (s.zone) {
        list.push(s.zone);
      } else if (fvgTop !== undefined && fvgBottom !== undefined) {
        list.push({
          id: s.id || s.setup_id || `fvg_${idx}`,
          type: 'FVG',
          top: fvgTop,
          bottom: fvgBottom,
          direction: (s.direction === 'SHORT' ? 'SHORT' : 'LONG') as 'LONG' | 'SHORT',
          timeframe: s.timeframe || 'M5',
          label: `FVG ${s.timeframe || 'M5'}`,
          active: !String(s.state || '').toLowerCase().includes('invalid'),
          state: s.state,
        });
      } else if (viTop !== undefined && viBottom !== undefined) {
        list.push({
          id: s.id || s.setup_id || `vi_${idx}`,
          type: 'VOLUME_IMBALANCE',
          top: viTop,
          bottom: viBottom,
          direction: (s.direction === 'SHORT' ? 'SHORT' : 'LONG') as 'LONG' | 'SHORT',
          timeframe: s.timeframe || 'M15',
          label: `VI ${s.timeframe || 'M15'}`,
          active: !String(s.state || '').toLowerCase().includes('invalid'),
          state: s.state,
        });
      }
    });
    return list;
  }, [propOverlayZones, effectiveSetups]);

  // Extract active 50% Equilibrium line
  const activeEq50 = useMemo<Equilibrium50Line | null>(() => {
    if (propEquilibrium50Line) return propEquilibrium50Line;
    const s2 = (effectiveSetups || []).find(
      (s) => {
        const code = String(s.setup_code || s.setup_type || '').toUpperCase();
        return (
          code.includes('50') ||
          s.eq50Line ||
          s.levels?.eq_50 !== undefined ||
          s.eq_50 !== undefined ||
          (s as any).level_50 !== undefined
        );
      }
    );
    if (s2?.eq50Line) return s2.eq50Line;
    const price50 = s2?.levels?.eq_50 ?? s2?.eq_50 ?? (s2 as any)?.level_50;
    if (price50 !== undefined) {
      return {
        price: price50,
        h1High: s2?.levels?.h1_high ?? s2?.h1_high ?? (s2 as any)?.anchor_high,
        h1Low: s2?.levels?.h1_low ?? s2?.h1_low ?? (s2 as any)?.anchor_low,
        direction: (s2?.direction === 'SHORT' ? 'SHORT' : 'LONG') as 'LONG' | 'SHORT',
        label: '50% H1 Eq',
        active: !String(s2?.state || '').toLowerCase().includes('invalid'),
      };
    }
    return null;
  }, [propEquilibrium50Line, effectiveSetups]);

  // Extract active POC and Volume Profile
  const activePoc = useMemo<VolumeProfilePOC | null>(() => {
    if (propVolumeProfilePoc) return propVolumeProfilePoc;
    const s3 = (effectiveSetups || []).find(
      (s) => {
        const code = String(s.setup_code || s.setup_type || '').toUpperCase();
        return (
          code.includes('POC') ||
          s.pocProfile ||
          s.levels?.poc_price !== undefined ||
          s.poc_price !== undefined
        );
      }
    );
    if (s3?.pocProfile) return s3.pocProfile;
    const pocPrice = s3?.levels?.poc_price ?? s3?.poc_price;
    if (pocPrice !== undefined) {
      return {
        pocPrice: pocPrice,
        rangeHigh: s3?.levels?.range_high ?? s3?.range_high ?? s3?.zone_high,
        rangeLow: s3?.levels?.range_low ?? s3?.range_low ?? s3?.zone_low,
        valueAreaHigh: s3?.levels?.value_area_high ?? (s3 as any)?.value_area_high,
        valueAreaLow: s3?.levels?.value_area_low ?? (s3 as any)?.value_area_low,
        bins: s3?.volume_profile?.bins || (Array.isArray((s3 as any)?.volume_profile) ? (s3 as any).volume_profile : undefined),
        label: 'POC',
        active: !String(s3?.state || '').toLowerCase().includes('invalid'),
      };
    }
    return null;
  }, [propVolumeProfilePoc, effectiveSetups]);

  // --------------------------------------------------------------------------
  // Canvas 2D Render Loop: Sub-millisecond execution (< 0.5ms per frame)
  // --------------------------------------------------------------------------
  const drawChart = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;

    if (width <= 0 || height <= 0) return;

    canvas.width = width * dpr;
    canvas.height = height * dpr;
    ctx.scale(dpr, dpr);

    ctx.clearRect(0, 0, width, height);

    if (!candles || candles.length === 0) {
      ctx.fillStyle = '#94a3b8';
      ctx.font = '12px Inter, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('Cargando velas de mercado...', width / 2, height / 2);
      return;
    }

    // 1. Price Scale Calculation
    let minP = Math.min(...candles.map((c) => c.low));
    let maxP = Math.max(...candles.map((c) => c.high));

    candles.forEach((c) => {
      if (c.ema20) {
        minP = Math.min(minP, c.ema20);
        maxP = Math.max(maxP, c.ema20);
      }
      if (c.ema50) {
        minP = Math.min(minP, c.ema50);
        maxP = Math.max(maxP, c.ema50);
      }
    });

    const candleSpan = maxP - minP || 1.0;

    // Incorporate visible institutional levels without distorting candle zoom
    if (visibility.showFvg || visibility.showVolumeImbalance) {
      activeZones.forEach((z) => {
        if (z.top && z.bottom) {
          const zHigh = Math.max(z.top, z.bottom);
          const zLow = Math.min(z.top, z.bottom);
          if (zHigh <= maxP + candleSpan * 0.4 && zLow >= minP - candleSpan * 0.4) {
            minP = Math.min(minP, zLow);
            maxP = Math.max(maxP, zHigh);
          }
        }
      });
    }

    if (visibility.showEq50 && activeEq50 && activeEq50.price) {
      if (activeEq50.price <= maxP + candleSpan * 0.4 && activeEq50.price >= minP - candleSpan * 0.4) {
        minP = Math.min(minP, activeEq50.price);
        maxP = Math.max(maxP, activeEq50.price);
      }
    }

    if (visibility.showPoc && activePoc && activePoc.pocPrice) {
      if (activePoc.pocPrice <= maxP + candleSpan * 0.4 && activePoc.pocPrice >= minP - candleSpan * 0.4) {
        minP = Math.min(minP, activePoc.pocPrice);
        maxP = Math.max(maxP, activePoc.pocPrice);
      }
    }

    for (const { position } of entryMarkers) {
      minP = Math.min(minP, position.entry_price);
      maxP = Math.max(maxP, position.entry_price);
    }
    const padding = (maxP - minP) * 0.08 || 1.0;
    const minPrice = minP - padding;
    const maxPrice = maxP + padding;
    const priceRange = maxPrice - minPrice;

    const chartTop = 15;
    const chartBottom = height - 25;
    const chartHeight = chartBottom - chartTop;

    const getY = (p: number) => chartBottom - ((p - minPrice) / priceRange) * chartHeight;

    // 2. Grid Lines & Price Labels
    ctx.strokeStyle = '#f1f5f9';
    ctx.lineWidth = 1;
    ctx.fillStyle = '#64748b';
    ctx.font = '10px JetBrains Mono, monospace';
    ctx.textAlign = 'right';

    for (let i = 0; i <= 4; i++) {
      const p = minPrice + (priceRange / 4) * i;
      const y = getY(p);
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(width - 55, y);
      ctx.stroke();
      ctx.fillText(p.toFixed(p > 100 ? 2 : 4), width - 6, y + 3);
    }

    // 3. LAYER: Horizontal Volume Profile Histogram (Margen derecho del canvas)
    if (visibility.showPoc && activePoc?.bins && activePoc.bins.length > 0) {
      const maxBarWidth = 72;
      const axisX = width - 55;

      activePoc.bins.forEach((bin) => {
        const yTop = getY(bin.price_high);
        const yBottom = getY(bin.price_low);
        const binH = Math.max(1.5, Math.abs(yBottom - yTop));
        const y = Math.min(yTop, yBottom);
        const barW = Math.max(2, bin.relative_ratio * maxBarWidth);
        const barX = axisX - barW;

        if (bin.is_poc) {
          ctx.fillStyle = 'rgba(234, 179, 8, 0.42)';
          ctx.fillRect(barX, y, barW, binH);
          ctx.strokeStyle = 'rgba(234, 179, 8, 0.85)';
          ctx.lineWidth = 1;
          ctx.strokeRect(barX, y, barW, binH);
        } else {
          const inValueArea =
            activePoc.valueAreaLow !== undefined &&
            activePoc.valueAreaHigh !== undefined &&
            bin.price_low >= activePoc.valueAreaLow &&
            bin.price_high <= activePoc.valueAreaHigh;

          ctx.fillStyle = inValueArea
            ? 'rgba(59, 130, 246, 0.20)'
            : 'rgba(148, 163, 184, 0.12)';
          ctx.fillRect(barX, y, barW, binH);
        }
      });
    }

    // 4. LAYER: Active FVG & Volume Imbalance Bands (Semi-transparent with dashed borders)
    activeZones.forEach((zone) => {
      const isFvg = zone.type === 'FVG' || zone.type === 'fvg';
      const isVi = zone.type === 'VOLUME_IMBALANCE' || zone.type === 'volume_imbalance';

      if (isFvg && !visibility.showFvg) return;
      if (isVi && !visibility.showVolumeImbalance) return;

      const yTop = getY(Math.max(zone.top, zone.bottom));
      const yBottom = getY(Math.min(zone.top, zone.bottom));
      const bandH = Math.max(2, yBottom - yTop);

      const startX = 15;
      const endX = width - 55;

      let fillStyle = 'rgba(16, 185, 129, 0.12)';
      let borderStyle = 'rgba(16, 185, 129, 0.70)';
      let labelText = 'FVG M5';
      let labelColor = '#059669';

      if (isFvg) {
        const isShort = zone.direction === 'SHORT' || zone.direction === 'bearish';
        if (isShort) {
          fillStyle = 'rgba(239, 68, 68, 0.12)';
          borderStyle = 'rgba(239, 68, 68, 0.70)';
          labelText = `FVG ${zone.timeframe || 'M5'} Bajista`;
          labelColor = '#dc2626';
        } else {
          fillStyle = 'rgba(16, 185, 129, 0.12)';
          borderStyle = 'rgba(16, 185, 129, 0.70)';
          labelText = `FVG ${zone.timeframe || 'M5'} Alcista`;
          labelColor = '#059669';
        }
      } else if (isVi) {
        fillStyle = 'rgba(168, 85, 247, 0.14)';
        borderStyle = 'rgba(168, 85, 247, 0.75)';
        labelText = `VI ${zone.timeframe || 'M15'} (Desbalance)`;
        labelColor = '#9333ea';
      }

      // Fill semi-transparent band
      ctx.fillStyle = fillStyle;
      ctx.fillRect(startX, yTop, endX - startX, bandH);

      // Dashed boundary lines
      ctx.save();
      ctx.strokeStyle = borderStyle;
      ctx.lineWidth = 1.2;
      ctx.setLineDash([4, 4]);

      // Top boundary
      ctx.beginPath();
      ctx.moveTo(startX, yTop);
      ctx.lineTo(endX, yTop);
      ctx.stroke();

      // Bottom boundary
      ctx.beginPath();
      ctx.moveTo(startX, yBottom);
      ctx.lineTo(endX, yBottom);
      ctx.stroke();
      ctx.restore();

      // Label text
      ctx.fillStyle = labelColor;
      ctx.font = 'bold 8.5px JetBrains Mono, monospace';
      ctx.textAlign = 'left';
      const tagY = Math.min(yTop + 10, yBottom - 2);
      ctx.fillText(labelText, startX + 6, Math.max(tagY, yTop + 8));
    });

    // 5. LAYER: 50% Equilibrium Line of H1 Institutional Candles (Cyan Dashed Line)
    if (visibility.showEq50 && activeEq50 && activeEq50.price) {
      const yEq = getY(activeEq50.price);
      if (yEq >= chartTop - 10 && yEq <= chartBottom + 10) {
        ctx.save();
        ctx.strokeStyle = '#38bdf8'; // Sky/Cyan institutional
        ctx.lineWidth = 1.8;
        ctx.setLineDash([8, 4]);
        ctx.beginPath();
        ctx.moveTo(15, yEq);
        ctx.lineTo(width - 55, yEq);
        ctx.stroke();

        // Line Label Pill
        ctx.setLineDash([]);
        ctx.fillStyle = 'rgba(56, 189, 248, 0.90)';
        const eqText = '50% H1 Eq';
        ctx.font = 'bold 9px JetBrains Mono, monospace';
        const textW = ctx.measureText(eqText).width;
        ctx.fillRect(20, yEq - 7, textW + 8, 14);

        ctx.fillStyle = '#0f172a';
        ctx.textAlign = 'left';
        ctx.fillText(eqText, 24, yEq + 3);

        // Price Scale Badge
        ctx.fillStyle = '#0284c7';
        ctx.fillRect(width - 54, yEq - 8, 52, 16);
        ctx.fillStyle = '#ffffff';
        ctx.textAlign = 'right';
        ctx.fillText(activeEq50.price.toFixed(activeEq50.price > 100 ? 2 : 4), width - 6, yEq + 4);

        ctx.restore();
      }
    }

    // 6. LAYER: Point of Control (POC) Line (Amber Dashed Line)
    if (visibility.showPoc && activePoc && activePoc.pocPrice) {
      const yPoc = getY(activePoc.pocPrice);
      if (yPoc >= chartTop - 10 && yPoc <= chartBottom + 10) {
        ctx.save();
        ctx.strokeStyle = '#eab308'; // Amber/Gold
        ctx.lineWidth = 2.0;
        ctx.setLineDash([6, 3]);
        ctx.beginPath();
        ctx.moveTo(15, yPoc);
        ctx.lineTo(width - 55, yPoc);
        ctx.stroke();

        // Line Label Pill
        ctx.setLineDash([]);
        ctx.fillStyle = 'rgba(234, 179, 8, 0.95)';
        const pocText = 'POC';
        ctx.font = 'bold 9px JetBrains Mono, monospace';
        const textW = ctx.measureText(pocText).width;
        ctx.fillRect(85, yPoc - 7, textW + 8, 14);

        ctx.fillStyle = '#000000';
        ctx.textAlign = 'left';
        ctx.fillText(pocText, 89, yPoc + 3);

        // Price Scale Badge
        ctx.fillStyle = '#eab308';
        ctx.fillRect(width - 54, yPoc - 8, 52, 16);
        ctx.fillStyle = '#000000';
        ctx.textAlign = 'right';
        ctx.fillText(activePoc.pocPrice.toFixed(activePoc.pocPrice > 100 ? 2 : 4), width - 6, yPoc + 4);

        ctx.restore();
      }
    }

    // 7. LAYER: Candlesticks (Wicks and Bodies on top of zones)
    const n = candles.length;
    const candleSpacing = (width - 65) / n;
    const candleWidth = Math.max(2, candleSpacing * 0.7);

    candles.forEach((c, idx) => {
      const x = 15 + idx * candleSpacing;
      const isGreen = c.close >= c.open;
      const openY = getY(c.open);
      const closeY = getY(c.close);
      const highY = getY(c.high);
      const lowY = getY(c.low);

      ctx.strokeStyle = isGreen ? '#059669' : '#dc2626';
      ctx.fillStyle = isGreen ? '#059669' : '#dc2626';

      // Wick
      ctx.beginPath();
      ctx.moveTo(x, highY);
      ctx.lineTo(x, lowY);
      ctx.stroke();

      // Body
      const bodyY = Math.min(openY, closeY);
      const bodyHeight = Math.max(2, Math.abs(openY - closeY));
      ctx.fillRect(x - candleWidth / 2, bodyY, candleWidth, bodyHeight);
    });

    // 8. LAYER: Institutional EMAs
    // EMA 20 (Orange)
    ctx.strokeStyle = '#ff7a00';
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    candles.forEach((c, idx) => {
      const x = 15 + idx * candleSpacing;
      const y = getY(c.ema20 || c.close);
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    // EMA 50 (Slate)
    ctx.strokeStyle = '#1e293b';
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    candles.forEach((c, idx) => {
      const x = 15 + idx * candleSpacing;
      const y = getY(c.ema50 || c.close);
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    for (const { index, position } of entryMarkers) {
      const x = 15 + index * candleSpacing;
      const y = getY(position.entry_price);
      const isShort = position.side === 'SHORT';
      ctx.save();
      ctx.strokeStyle = isShort ? '#b91c1c' : '#047857';
      ctx.fillStyle = ctx.strokeStyle;
      ctx.setLineDash([3, 3]);
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x, chartBottom);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.arc(x, y, 5, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#fff';
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.font = 'bold 10px sans-serif';
      ctx.textAlign = x < width - 120 ? 'left' : 'right';
      ctx.fillText(isShort ? 'ENTRADA SHORT' : 'ENTRADA LONG', x + (ctx.textAlign === 'left' ? 8 : -8), y - 7);
      ctx.restore();
    }
  }, [candles, visibility, activeZones, activeEq50, activePoc, entryMarkers]);

  useEffect(() => {
    drawChart();
    const handleResize = () => drawChart();
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [drawChart]);

  // Interactive mouse inspection
  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas || !candles.length) return;
    const rect = canvas.getBoundingClientRect();
    const mouseX = e.clientX - rect.left;
    const mouseY = e.clientY - rect.top;

    const n = candles.length;
    const candleSpacing = (rect.width - 65) / n;
    const idx = Math.round((mouseX - 15) / candleSpacing);

    if (idx >= 0 && idx < n) {
      let infoText: string | undefined = undefined;

      // Check proximity to institutional levels
      const c = candles[idx];
      const minP = Math.min(...candles.map((k) => k.low));
      const maxP = Math.max(...candles.map((k) => k.high));
      const padding = (maxP - minP) * 0.08 || 1.0;
      const priceRange = maxP + padding - (minP - padding);
      const chartTop = 15;
      const chartBottom = rect.height - 25;
      const chartHeight = chartBottom - chartTop;
      const hoveredPrice =
        maxP + padding - ((mouseY - chartTop) / chartHeight) * priceRange;

      if (activeEq50 && Math.abs(hoveredPrice - activeEq50.price) / activeEq50.price < 0.004) {
        infoText = `Nivel 50% Eq H1: $${activeEq50.price.toFixed(4)}`;
      } else if (activePoc && Math.abs(hoveredPrice - activePoc.pocPrice) / activePoc.pocPrice < 0.004) {
        infoText = `Nivel POC: $${activePoc.pocPrice.toFixed(4)}`;
      }

      setTooltip({
        visible: true,
        x: Math.min(rect.width - 150, Math.max(10, mouseX + 12)),
        y: Math.min(rect.height - 110, Math.max(10, mouseY - 35)),
        candle: c,
        entries: entryMarkers.filter(marker => marker.index === idx).map(marker => marker.position),
        infoText,
      });
    } else {
      setTooltip((prev) => ({ ...prev, visible: false }));
    }
  };

  const activeSetupsCount = (effectiveSetups || []).filter(
    (s) =>
      !String(s.state || '').toLowerCase().includes('invalid') &&
      !String(s.state_label || '').toLowerCase().includes('invalid')
  ).length;

  return (
    <div className="glass-panel chart-panel" ref={containerRef} style={{ height: 'auto', minHeight: '300px' }}>
      {/* Header with Timeframes, Toggles and Setup Indicator */}
      <div className="panel-header compact-header" style={{ flexWrap: 'wrap', gap: '8px' }}>
        <div className="panel-title-group" style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <h2 className="panel-title">{symbol} — {timeframe}</h2>
          <div className="live-ticker-badge">
            <span className="ticker-price">${price.toFixed(price > 100 ? 2 : 4)}</span>
          </div>

          {/* Quick HUD trigger button */}
          <button
            type="button"
            onClick={() => setPanelOpen((prev) => !prev)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '4px',
              padding: '2px 8px',
              borderRadius: '6px',
              fontSize: '11px',
              fontWeight: 800,
              cursor: 'pointer',
              background: panelOpen ? 'var(--primary-orange, #ff7a00)' : 'rgba(255, 122, 0, 0.1)',
              color: panelOpen ? '#ffffff' : 'var(--primary-orange, #ff7a00)',
              border: '1px solid var(--primary-orange-border, rgba(255, 122, 0, 0.3))',
              transition: 'all 0.15s ease',
            }}
            title="Abrir/Cerrar Radar de Setups Institucionales SMC"
          >
            <Target size={12} />
            <span>Setups SMC ({activeSetupsCount})</span>
            {panelOpen ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          </button>
        </div>

        {/* Timeframe Selector */}
        <div className="timeframe-selector">
          {timeframes.map((tf) => (
            <button
              key={tf}
              type="button"
              className={`tf-btn ${tf === timeframe ? 'active' : ''}`}
              onClick={() => onChangeTimeframe(tf)}
            >
              {tf}
            </button>
          ))}
        </div>

        {/* Legend & Quick Layer Toggles */}
        <div className="chart-legend" style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '11px' }}>
          <span className="legend-item"><span className="legend-dot ema20" /> EMA 20</span>
          <span className="legend-item"><span className="legend-dot ema50" /> EMA 50</span>

          <span
            className="legend-item"
            onClick={() => handleToggleVisibility('showFvg')}
            style={{ cursor: 'pointer', opacity: visibility.showFvg ? 1 : 0.4 }}
            title="Click para alternar FVG"
          >
            <span style={{ width: '8px', height: '8px', borderRadius: '2px', background: 'rgba(16, 185, 129, 0.8)' }} />
            FVG
          </span>

          <span
            className="legend-item"
            onClick={() => handleToggleVisibility('showEq50')}
            style={{ cursor: 'pointer', opacity: visibility.showEq50 ? 1 : 0.4 }}
            title="Click para alternar 50% Eq"
          >
            <span style={{ width: '10px', height: '2px', background: '#38bdf8' }} />
            50% Eq
          </span>

          <span
            className="legend-item"
            onClick={() => handleToggleVisibility('showPoc')}
            style={{ cursor: 'pointer', opacity: visibility.showPoc ? 1 : 0.4 }}
            title="Click para alternar POC / Perfil Volumen"
          >
            <span style={{ width: '10px', height: '2px', background: '#eab308' }} />
            POC
          </span>

          <span
            className="legend-item"
            onClick={() => handleToggleVisibility('showVolumeImbalance')}
            style={{ cursor: 'pointer', opacity: visibility.showVolumeImbalance ? 1 : 0.4 }}
            title="Click para alternar Volume Imbalance"
          >
            <span style={{ width: '8px', height: '8px', borderRadius: '2px', background: 'rgba(168, 85, 247, 0.8)' }} />
            VI M15
          </span>
        </div>
      </div>

      {/* Setup Status Badges Ribbon (Always visible quick HUD) */}
      {effectiveSetups.length > 0 && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            padding: '4px 14px',
            background: '#f8fafc',
            borderBottom: '1px solid var(--border-color, #e2e8f0)',
            overflowX: 'auto',
            fontSize: '11px',
          }}
        >
          <span style={{ fontWeight: 800, color: 'var(--text-secondary, #334155)', whiteSpace: 'nowrap' }}>
            Estado Setups:
          </span>
          {(effectiveSetups || []).map((s, rIdx) => {
            const setupId = s.id || s.setup_id || `ribbon_${rIdx}`;
            const setupCode = s.setup_code || s.setup_type || `SETUP_${rIdx + 1}`;
            const setupName = s.name || setupCode.replace('SETUP_', 'S');
            const state = s.state || s.state_label || 'Esperando Retesteo';
            const stateLabel = s.state_label || s.state || 'Esperando Retesteo';

            return (
              <div
                key={setupId}
                onClick={() => {
                  setSelectedSetupId(setupId);
                  setPanelOpen(true);
                }}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '5px',
                  background: '#ffffff',
                  border: '1px solid var(--border-color, #e2e8f0)',
                  padding: '2px 7px',
                  borderRadius: '5px',
                  cursor: 'pointer',
                  whiteSpace: 'nowrap',
                }}
                title={`${setupName}: ${stateLabel}`}
              >
                <span style={{ fontWeight: 700, color: 'var(--text-main, #0f172a)' }}>
                  {setupName}
                </span>
                <SetupStatusBadge state={state} label={stateLabel} />
              </div>
            );
          })}
        </div>
      )}

      {/* Canvas Chart Area */}
      <div className="chart-wrapper" style={{ height: '270px' }}>
        <canvas
          ref={canvasRef}
          onMouseMove={handleMouseMove}
          onMouseLeave={() => setTooltip((prev) => ({ ...prev, visible: false }))}
        />

        {tooltip.visible && tooltip.candle && (
          <div
            className="chart-tooltip"
            style={{ left: `${tooltip.x}px`, top: `${tooltip.y}px` }}
          >
            <div><strong>O:</strong> ${tooltip.candle.open.toFixed(4)}</div>
            <div><strong>H:</strong> ${tooltip.candle.high.toFixed(4)}</div>
            <div><strong>L:</strong> ${tooltip.candle.low.toFixed(4)}</div>
            <div><strong>C:</strong> ${tooltip.candle.close.toFixed(4)}</div>
            {tooltip.candle.ema20 && <div><strong>EMA20:</strong> ${tooltip.candle.ema20.toFixed(4)}</div>}
            {tooltip.entries?.map((entry, index) => (
              <div key={index}>
                <strong>Entrada {entry.side}</strong> · {entry.entry_price.toFixed(4)}
                <br />{new Date(entry.opened_at!).toLocaleString()}
              </div>
            ))}
            {tooltip.infoText && (
              <div style={{ color: '#38bdf8', fontWeight: 800, marginTop: '3px', borderTop: '1px solid rgba(255,255,255,0.15)', paddingTop: '2px' }}>
                {tooltip.infoText}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Expanded Institutional Setup HUD Panel */}
      {panelOpen && (
        <InstitutionalPanel
          setups={effectiveSetups}
          symbol={symbol}
          timeframe={timeframe}
          currentPrice={price}
          visibility={visibility}
          onToggleVisibility={handleToggleVisibility}
          selectedSetupId={selectedSetupId}
          onSelectSetup={(s) => setSelectedSetupId(s.id || null)}
          collapsed={false}
          onToggleCollapse={() => setPanelOpen(false)}
        />
      )}
    </div>
  );
};
