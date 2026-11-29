/**
 * ChatPopup.jsx — Conversational AI interface
 *
 * WHAT IT DOES:
 *   - Floating chat popup (FAB button in Shell)
 *   - Sends messages to backend via WebSocket (primary) or HTTP POST /chat (fallback)
 *   - Receives streaming status updates via WebSocket ("Searching properties...")
 *   - Shows suggestion chips for guided interaction
 *   - Receives proactive messages injected by Shell after simulate events
 *
 * MESSAGE FLOW:
 *   User types → send() → WebSocket.send({action: "sendMessage", prompt, session_id})
 *     → Backend: index.py _handle_websocket() → chat.py handle_chat_ws()
 *     → Agent processes (AgentCore or inline fallback)
 *     → WebSocket pushes back: {type: "status"} then {type: "done", text, suggestions}
 *
 *   Fallback (WS down): send() → api.chat(prompt) → POST /chat → handle_chat()
 *     → Returns {result, suggestions} → displayed directly
 *
 * BACKEND SIDE EFFECTS (on every message):
 *   1. Chat history appended to state
 *   2. AgentCore Memory written (for future recall)
 *   3. Knowledge gaps resolved if answer detected
 *   4. Priorities re-scored from keywords (_extract_and_rescore)
 *   5. Suburbs re-ranked with new priorities
 *   All persisted to DynamoDB. On chat close, Shell.fetchState() refreshes all tabs.
 *
 * PROACTIVE MESSAGES:
 *   When Shell.simulate() returns a proactive_message, it sets chatInitial + opens chat.
 *   This component detects the new initialMessage via msgKey and appends it.
 *
 * PROPS:
 *   chatHistory     — existing messages from state (restored on reopen)
 *   initialMessage  — proactive message to inject {text, suggestions, autoSend?}
 *   onClose         — called when user closes; Shell re-fetches state
 *   onAction        — called after agent responds; Shell can refresh if needed
 */
import { useState, useRef, useEffect, useCallback } from 'react';
import { api } from '../utils/api';
import { icon } from '../utils/icons';
import config from '../utils/config';
import { DATA_SCOPE } from './ConsentModal';

// Kept byte-identical to WALK_QUESTION in backend/api/chat.py, which is where every later
// suggestion set comes from. tests/test_chat_deferral.py asserts the two agree.
export const WALK_QUESTION = 'Find houses within walking distance of the school';

// Which of chat.py's four answer paths served this turn, reported in the "mode" field.
// agentcore/green is the Runtime answering - the normal case in every module;
// orchestrator/indigo is the API Lambda fallback, meaning the Runtime did not answer.
// "orchestrator" must not share a colour with "error" - a degraded answer is not a fault.
export const MODE_COLOUR = {
  agentcore: '#22c55e',     // green  - AgentCore Runtime, holds every Gateway tool
  orchestrator: '#6366f1',  // indigo - the same banker, run inline in the API Lambda
  inline: '#f59e0b',        // amber  - inline Converse fallback
  guardrail: '#a855f7',     // purple - a Bedrock Guardrail declined before any model ran
  error: '#ef4444',         // red    - nothing answered
};

// The opening chips, with the walk question guaranteed present.
// WHY: Module 2 asks the participant to press this one chip - before registering the tool and
// again after - so it has to survive a proactive message arriving with suggestions of its own.
// It did not: a readiness nudge ("you're ready to buy!") replaced the opening set wholesale and
// left nothing to click, which reads as the chip being missing from the app.
export function withWalkChip(list) {
  const base = list && list.length ? list : ['Am I ready to buy?', 'What can I afford?'];
  return base.includes(WALK_QUESTION) ? base : [...base, WALK_QUESTION];
}

export default function ChatPopup({ onClose, onAction, initialMessage, msgKey, profileName, chatHistory, sessionId }) {
  const name = profileName || 'there';
  const [messages, setMessages] = useState(() => {
    const msgs = [];
    if (chatHistory && chatHistory.length > 0) {
      chatHistory
        .filter(m => m.content && m.content[0] && m.content[0].text)
        .forEach(m => msgs.push({ role: m.role === 'assistant' ? 'agent' : m.role, text: m.content[0].text }));
    }
    if (msgs.length === 0) {
      msgs.push({ role: 'agent', text: `Hi ${name}! How can I help with your housing journey?` });
    }
    return msgs;
  });
  // Opening chips only. Every later set comes from the backend's _get_suggestions(), which does
  // not run on the first turn of a fresh popup — hence the walk chip being seeded here too.
  // WALK_QUESTION must match chat.py exactly — Module 2 demonstrates its before/after by
  // pressing this one chip twice, so a reworded copy here breaks that comparison.
  const [suggestions, setSuggestions] = useState(withWalkChip(initialMessage?.suggestions));
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState('');
  const [agentMode, setAgentMode] = useState('');
  // Set when the agent's connect_open_banking was refused for want of a click (see chat.py
  // _consent_request). Only these buttons, via POST /consent, can grant it - typing "yes" cannot.
  const [consent, setConsent] = useState(null);
  const endRef = useRef(null);
  const wsRef = useRef(null);
  const pendingRef = useRef(false);
  const requestTimerRef = useRef(null);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages]);

  // Append proactive message when a new one arrives while chat is open
  useEffect(() => {
    if (initialMessage && msgKey > 0) {
      if (initialMessage.autoSend) {
        send(initialMessage.text);
      } else {
        setMessages(m => [...m, { role: 'agent', text: initialMessage.text }]);
        setSuggestions(withWalkChip(initialMessage.suggestions));
      }
    }
  }, [msgKey]);

  // WebSocket connection
  const connectWs = useCallback(() => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) return;
    const ws = new WebSocket(config.wsUrl);
    ws.onmessage = (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch {
        if (pendingRef.current) {
          pendingRef.current = false;
          clearTimeout(requestTimerRef.current);
          setMessages(m => [...m, { role: 'agent', text: "Sorry, I couldn't read the response. Please try again." }]);
          setAgentMode('error');
          setLoading(false);
          setStatus('');
        }
        return;
      }
      if (data.type === 'status') {
        setStatus(data.text);
      } else if (data.type === 'done') {
        pendingRef.current = false;
        clearTimeout(requestTimerRef.current);
        setMessages(m => [...m, { role: 'agent', text: data.text }]); if (onAction) onAction();
        setSuggestions(data.suggestions || []);
        setConsent(data.consent_request || null);
        setAgentMode(data.mode || 'unknown');
        setLoading(false);
        setStatus('');
      } else if (data.type === 'error') {
        pendingRef.current = false;
        clearTimeout(requestTimerRef.current);
        setMessages(m => [...m, { role: 'agent', text: data.text }]); if (onAction) onAction();
        setAgentMode('error');
        setLoading(false);
        setStatus('');
      }
    };
    const handleDisconnect = () => {
      wsRef.current = null;
      if (pendingRef.current) {
        pendingRef.current = false;
        clearTimeout(requestTimerRef.current);
        setMessages(m => [...m, { role: 'agent', text: "The chat connection was interrupted. Please try again." }]);
        setAgentMode('error');
        setLoading(false);
        setStatus('');
      }
    };
    ws.onerror = handleDisconnect;
    ws.onclose = handleDisconnect;
    wsRef.current = ws;
  }, []);

  useEffect(() => {
    connectWs();
    return () => {
      pendingRef.current = false;
      clearTimeout(requestTimerRef.current);
      wsRef.current?.close();
    };
  }, [connectWs]);

  const send = async (text) => {
    if (!text.trim() || loading) return;
    const userMsg = text.trim();
    setInput('');
    setSuggestions([]);
    setMessages(m => [...m, { role: 'user', text: userMsg }]);
    setLoading(true);

    // Try WebSocket first
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      pendingRef.current = true;
      clearTimeout(requestTimerRef.current);
      requestTimerRef.current = setTimeout(() => {
        if (!pendingRef.current) return;
        pendingRef.current = false;
        setMessages(m => [...m, { role: 'agent', text: "This is taking longer than expected. Please try again." }]);
        setAgentMode('error');
        setLoading(false);
        setStatus('');
        wsRef.current?.close();
      }, 65000);
      wsRef.current.send(JSON.stringify({ action: 'sendMessage', prompt: userMsg, session_id: sessionId }));
    } else {
      // Fallback to HTTP if WebSocket not connected
      try {
        const data = await api.chat(userMsg);
        setMessages(m => [...m, { role: 'agent', text: data.result }]);
        if (data.suggestions) setSuggestions(data.suggestions);
        setConsent(data.consent_request || null);
        if (onAction) onAction();
      } catch {
        setMessages(m => [...m, { role: 'agent', text: "Sorry, I couldn't connect. Try again." }]);
      }
      setLoading(false);
    }
  };

  const decide = async (decision) => {
    setConsent(null);
    setLoading(true);
    try {
      const res = await api.consent(decision);
      const text = decision === 'allow'
        ? (res.proactive_message?.text || 'Connected — I can see your finances now.')
        : 'No problem — nothing has been shared. You can connect whenever you are ready.';
      setMessages(m => [...m, { role: 'agent', text }]);
      if (res.proactive_message?.suggestions) setSuggestions(res.proactive_message.suggestions);
      if (onAction) onAction();
    } catch {
      setMessages(m => [...m, { role: 'agent', text: "Sorry, I couldn't record that. Please try again." }]);
    } finally {
      setLoading(false);
    }
  };

  // Start over in the chat only. The server drops the transcript and the Runtime session; the
  // Journey, Dream, Discover and Simulate pages keep everything. Reset Demo is the other button.
  const startNewConversation = async () => {
    if (loading) return;
    setLoading(true);
    try {
      await api.simulate('new_conversation');
      setMessages([{ role: 'agent', text: `Hi ${name}! How can I help with your housing journey?` }]);
      setSuggestions(withWalkChip(null));
      setConsent(null);
      setAgentMode('');
      setStatus('');
      if (onAction) onAction();
    } catch (e) {
      setMessages(m => [...m, { role: 'agent', text: "Sorry, I couldn't start a new conversation. Please try again." }]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="chat-popup">
      <div className="chat-header">
        <span>{icon.chat}AI Personal Banker</span>
        <div style={{display:'flex',alignItems:'center',gap:'8px'}}>
          {agentMode && <span title={agentMode} style={{width:10,height:10,borderRadius:'50%',background:MODE_COLOUR[agentMode]||MODE_COLOUR.error,boxShadow:`0 0 6px ${MODE_COLOUR[agentMode]||MODE_COLOUR.error}`}}></span>}
          <button className="chat-new" onClick={startNewConversation} disabled={loading} title="New conversation: clears this chat only, the rest of the demo is kept">{icon.refresh}<span className="chat-new-label">New conversation</span></button>
          <button onClick={onClose}>✕</button>
        </div>
      </div>
      <div className="chat-messages">
        {messages.map((m, i) => (
          <div key={i} className={`chat-msg ${m.role}`} dangerouslySetInnerHTML={{ __html: fmt(m.text) }} />
        ))}
        {consent && !loading && (
          <div className="chat-consent">
            <strong>Connect your accounts via {consent.partner}?</strong>
            <span className="muted">Read-only. No credentials stored. Revoke anytime.</span>
            {DATA_SCOPE.map(item => (
              <div key={item.label} className="consent-scope-item">
                <span className="consent-scope-icon">{item.icon}</span>
                <div><strong>{item.label}</strong><span className="muted"> — {item.detail}</span></div>
              </div>
            ))}
            <div className="chat-consent-actions">
              <button className="btn-primary" onClick={() => decide('allow')}>Allow</button>
              <button className="btn-outline" onClick={() => decide('decline')}>Not now</button>
            </div>
          </div>
        )}
        {loading && <div className="chat-msg agent typing">{status || 'Thinking...'}</div>}
        <div ref={endRef} />
      </div>
      {suggestions.length > 0 && !loading && (
        <div className="chat-suggestions">
          {suggestions.map(s => (
            <button key={s} onClick={() => send(s)}>{s}</button>
          ))}
        </div>
      )}
      <div className="chat-input">
        <input
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && send(input)}
          placeholder="Ask me anything..."
        />
        <button onClick={() => send(input)} disabled={!input.trim() || loading}>→</button>
      </div>
    </div>
  );
}

function fmt(text) {
  return text
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/^---$/gm, '<hr>')
    .replace(/\n/g, '<br>');
}
