#property copyright "Nexus Quantum"
#property version   "1.00"
#property strict
#property description "Safety-only position guardian. It never opens market positions."

input bool   EnableGuardian          = false;
input long   GuardianMagic           = 26082401;
input string ManagedCommentPrefix    = "NEXUS";
input bool   ManageCurrentChartOnly  = true;
input double EmergencyStopPct        = 0.00060;
input double BreakEvenTriggerPct     = 0.00070;
input int    BreakEvenOffsetPoints   = 3;
input double TrailingActivationPct   = 0.00100;
input double TrailingDistancePct     = 0.00050;
input int    TimerMilliseconds       = 250;

bool IsManagedPosition()
{
   long magic = PositionGetInteger(POSITION_MAGIC);
   string comment = PositionGetString(POSITION_COMMENT);
   if(magic == GuardianMagic)
      return true;
   return ManagedCommentPrefix != "" && StringFind(comment, ManagedCommentPrefix) == 0;
}

bool IsBetterStop(const ENUM_POSITION_TYPE type, const double current_sl, const double candidate, const double point)
{
   if(candidate <= 0.0)
      return false;
   if(current_sl <= 0.0)
      return true;
   if(type == POSITION_TYPE_BUY)
      return candidate > current_sl + point;
   return candidate < current_sl - point;
}

bool ModifyStop(const ulong ticket, const string symbol, const double stop_loss, const double take_profit)
{
   MqlTradeRequest request = {};
   MqlTradeResult result = {};
   request.action = TRADE_ACTION_SLTP;
   request.position = ticket;
   request.symbol = symbol;
   request.sl = stop_loss;
   request.tp = take_profit;

   if(!OrderSend(request, result))
   {
      PrintFormat("NexusGuardian: OrderSend fallo ticket=%I64u error=%d", ticket, GetLastError());
      return false;
   }
   if(result.retcode != TRADE_RETCODE_DONE && result.retcode != TRADE_RETCODE_NO_CHANGES)
   {
      PrintFormat("NexusGuardian: SL rechazado ticket=%I64u retcode=%u comment=%s",
                  ticket, result.retcode, result.comment);
      return false;
   }
   return true;
}

void ProtectPosition(const ulong ticket)
{
   if(!PositionSelectByTicket(ticket) || !IsManagedPosition())
      return;

   string symbol = PositionGetString(POSITION_SYMBOL);
   if(ManageCurrentChartOnly && symbol != _Symbol)
      return;

   ENUM_POSITION_TYPE type = (ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
   double open_price = PositionGetDouble(POSITION_PRICE_OPEN);
   double current_sl = PositionGetDouble(POSITION_SL);
   double current_tp = PositionGetDouble(POSITION_TP);
   double point = SymbolInfoDouble(symbol, SYMBOL_POINT);
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   long stops_level = SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL);
   double min_distance = MathMax((double)stops_level * point, point);

   MqlTick tick;
   if(point <= 0.0 || open_price <= 0.0 || !SymbolInfoTick(symbol, tick))
      return;

   double market_price = type == POSITION_TYPE_BUY ? tick.bid : tick.ask;
   double favorable_pct = type == POSITION_TYPE_BUY
      ? (market_price - open_price) / open_price
      : (open_price - market_price) / open_price;
   double candidate = current_sl;

   if(current_sl <= 0.0 && EmergencyStopPct > 0.0)
      candidate = type == POSITION_TYPE_BUY
         ? open_price * (1.0 - EmergencyStopPct)
         : open_price * (1.0 + EmergencyStopPct);

   if(BreakEvenTriggerPct > 0.0 && favorable_pct >= BreakEvenTriggerPct)
   {
      double break_even = type == POSITION_TYPE_BUY
         ? open_price + BreakEvenOffsetPoints * point
         : open_price - BreakEvenOffsetPoints * point;
      candidate = type == POSITION_TYPE_BUY
         ? MathMax(candidate, break_even)
         : (candidate <= 0.0 ? break_even : MathMin(candidate, break_even));
   }

   if(TrailingActivationPct > 0.0
      && TrailingDistancePct > 0.0
      && favorable_pct >= TrailingActivationPct)
   {
      double trailing = type == POSITION_TYPE_BUY
         ? market_price * (1.0 - TrailingDistancePct)
         : market_price * (1.0 + TrailingDistancePct);
      candidate = type == POSITION_TYPE_BUY
         ? MathMax(candidate, trailing)
         : (candidate <= 0.0 ? trailing : MathMin(candidate, trailing));
   }

   if(type == POSITION_TYPE_BUY)
      candidate = MathMin(candidate, tick.bid - min_distance);
   else
      candidate = MathMax(candidate, tick.ask + min_distance);

   candidate = NormalizeDouble(candidate, digits);
   if(IsBetterStop(type, current_sl, candidate, point))
   {
      if(ModifyStop(ticket, symbol, candidate, current_tp))
         PrintFormat("NexusGuardian: SL protegido ticket=%I64u symbol=%s sl=%.*f",
                     ticket, symbol, digits, candidate);
   }
}

void ProtectAll()
{
   if(!EnableGuardian)
      return;

   for(int index = PositionsTotal() - 1; index >= 0; --index)
   {
      ulong ticket = PositionGetTicket(index);
      if(ticket > 0)
         ProtectPosition(ticket);
   }
}

int OnInit()
{
   if(TimerMilliseconds < 100)
      return INIT_PARAMETERS_INCORRECT;
   EventSetMillisecondTimer(TimerMilliseconds);
   PrintFormat("NexusGuardian cargado. Activo=%s magic=%I64d chart=%s",
               EnableGuardian ? "true" : "false", GuardianMagic, _Symbol);
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
}

void OnTimer()
{
   ProtectAll();
}

void OnTick()
{
   ProtectAll();
}
