/**
 * ArchitectureModal.jsx — System architecture diagram overlay
 *
 * WHAT IT SHOWS:
 *   - Visual node graph of the system architecture
 *   - Three layers: Experience (app, chat, auth), Integration (CDN, API, Lambda),
 *     Intelligence (AgentCore, LLM, bank systems), Partners (MCP connections)
 *   - Animated connection lines between nodes
 *   - Hover reveals AWS service names
 *
 * PURPOSE:
 *   For builder/architect audiences during demo — shows what's under the hood.
 *   Opened via avatar menu → "Architecture".
 */
import { useState } from 'react';

const NODES = [
  // Experience layer
  { id: 'app', label: 'Banking App', hover: 'React 19 + Vite', emoji: '📱', x: 260, y: 70 },
  { id: 'assistant', label: 'AI Assistant', hover: 'Chat Interface', emoji: '💬', x: 400, y: 70 },
  { id: 'auth', label: 'Identity', hover: 'Amazon Cognito', icon: '/icons/cognito.svg', x: 540, y: 70 },
  // Integration layer
  { id: 'cdn', label: 'Edge', hover: 'Amazon CloudFront', icon: '/icons/cloudfront.svg', x: 260, y: 185 },
  { id: 'api', label: 'Gateway', hover: 'Amazon API Gateway', icon: '/icons/apigateway.svg', x: 400, y: 185 },
  { id: 'compute', label: 'APIs', hover: 'AWS Lambda', icon: '/icons/lambda.svg', x: 540, y: 185 },
  // Intelligence
  { id: 'agent', label: 'AgentCore', hover: 'Bedrock AgentCore', icon: '/icons/bedrock.svg', x: 260, y: 300 },
  { id: 'llm', label: 'LLM (Nova Pro)', hover: 'Amazon Bedrock', icon: '/icons/bedrock.svg', x: 400, y: 300 },
  { id: 'db', label: 'Bank Systems', hover: 'Systems of Record', icon: '/icons/dynamodb.svg', x: 540, y: 300 },
  // Ecosystem
  { id: 'gateway', label: 'MCP Gateway', hover: 'AgentCore Gateway', icon: '/icons/bedrock.svg', x: 400, y: 410 },
  // Partners
  { id: 'ob', label: 'Open Banking', hover: 'Open Banking partner', emoji: '🏦', x: 150, y: 505, partner: true },
  { id: 'credit', label: 'Credit', hover: 'Credit bureau', emoji: '📊', x: 270, y: 505, partner: true },
  { id: 'property', label: 'Property', hover: 'Property portal', emoji: '🏠', x: 390, y: 505, partner: true },
  { id: 'valuation', label: 'Valuation', hover: 'Valuation service', emoji: '📈', x: 510, y: 505, partner: true },
  { id: 'title', label: 'Title', hover: 'via Land Registry', emoji: '📜', x: 630, y: 505, partner: true },
  { id: 'insurance', label: 'Insurance', hover: 'Insurance provider', emoji: '🛡️', x: 750, y: 505, partner: true },
];

const CONNECTIONS = [
  { from: 'app', to: 'assistant', flow: 'user' },
  { from: 'app', to: 'cdn', flow: 'user' },
  { from: 'assistant', to: 'api', flow: 'chat' },
  { from: 'cdn', to: 'api', flow: 'user' },
  { from: 'api', to: 'compute', flow: 'user' },
  { from: 'compute', to: 'db', flow: 'data' },
  { from: 'compute', to: 'agent', flow: 'chat' },
  { from: 'compute', to: 'llm', flow: 'data' },
  { from: 'agent', to: 'llm', flow: 'chat' },
  { from: 'agent', to: 'gateway', flow: 'chat' },
  { from: 'gateway', to: 'ob', flow: 'chat' },
  { from: 'gateway', to: 'credit', flow: 'chat' },
  { from: 'gateway', to: 'property', flow: 'chat' },
  { from: 'gateway', to: 'valuation', flow: 'chat' },
  { from: 'gateway', to: 'title', flow: 'chat' },
  { from: 'gateway', to: 'insurance', flow: 'chat' },
];

const DECISIONS = [
  { icon: '💬', text: '"I want to buy a home" — not "apply for a mortgage"' },
  { icon: '🧠', text: 'The agent understands your intent and acts on it' },
  { icon: '✨', text: 'No forms, no uploads — your data already tells the story' },
  { icon: '🤝', text: 'Every partner works for you, coordinated invisibly' },
  { icon: '🏡', text: 'From dreaming to moving in — one continuous experience' },
];

const NODE_W = 94, NODE_H = 62;

function getPath(a, b) {
  // Same layer (horizontal): straight line
  if (Math.abs(a.y - b.y) < 20) {
    return `M${a.x + NODE_W / 2},${a.y} L${b.x - NODE_W / 2},${b.y}`;
  }
  // Cross-layer: straight vertical or angled line
  return `M${a.x},${a.y + NODE_H / 2} L${b.x},${b.y - NODE_H / 2}`;
}

export default function ArchitectureModal({ onClose }) {
  const [hovered, setHovered] = useState(null);
  const nodeMap = Object.fromEntries(NODES.map(n => [n.id, n]));

  return (
    <div className="arch-overlay" onClick={onClose}>
      <div className="arch-modal" onClick={e => e.stopPropagation()}>
        <button className="arch-close" onClick={onClose}>✕</button>
        <h2 className="arch-title">🏠 Housing Ecosystem Architecture</h2>

        <div className="arch-canvas">
          <svg viewBox="0 0 900 560" className="arch-svg">
            {/* Lane backgrounds */}
            <rect x="40" y="30" width="820" height="95" rx="12" className="arch-lane arch-lane--customer" />
            <rect x="40" y="140" width="820" height="95" rx="12" className="arch-lane arch-lane--perimeter" />
            <rect x="40" y="250" width="820" height="95" rx="12" className="arch-lane arch-lane--intelligence" />
            <rect x="40" y="360" width="820" height="185" rx="12" className="arch-lane arch-lane--ecosystem" />

            {/* Lane labels */}
            <text x="60" y="48" className="arch-lane-label">✨ Experience</text>
            <text x="60" y="158" className="arch-lane-label">🔗 Integration Layer</text>
            <text x="60" y="268" className="arch-lane-label">🧠 Intelligence Layer</text>
            <text x="60" y="378" className="arch-lane-label">🌐 Ecosystem Partners</text>

            {/* Connection paths */}
            {CONNECTIONS.map((c, i) => {
              const path = getPath(nodeMap[c.from], nodeMap[c.to]);
              const dur = c.flow === 'chat' ? '3s' : c.flow === 'data' ? '2s' : '2.5s';
              return (
                <g key={i}>
                  <path d={path} className="arch-path" />
                  <circle r="4" className={`arch-pulse arch-pulse--${c.flow}`}>
                    <animateMotion dur={dur} repeatCount="indefinite" path={path} />
                  </circle>
                </g>
              );
            })}

            {/* Nodes */}
            {NODES.map(node => {
              const isHovered = hovered === node.id;
              return (
                <g key={node.id}
                   onMouseEnter={() => setHovered(node.id)}
                   onMouseLeave={() => setHovered(null)}
                   className={`arch-node ${isHovered ? 'arch-node--active' : ''}`}>
                  <rect
                    x={node.x - NODE_W / 2} y={node.y - NODE_H / 2}
                    width={NODE_W} height={NODE_H} rx="12"
                    className={`arch-node-bg ${node.partner ? 'arch-node-bg--partner' : ''}`}
                  />
                  {node.emoji ? (
                    <text x={node.x} y={node.y - 4} className="arch-node-icon">{node.emoji}</text>
                  ) : (
                    <image
                      href={node.icon}
                      x={node.x - 15} y={node.y - 26}
                      width="30" height="30"
                    />
                  )}
                  <text x={node.x} y={node.y + 22} className="arch-node-label">
                    {isHovered ? node.hover : node.label}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        <div className="arch-decisions">
          <h3>💡 Customer Impact</h3>
          <ul>
            {DECISIONS.map((d, i) => <li key={i}><span className="arch-decision-icon">{d.icon}</span>{d.text}</li>)}
          </ul>
        </div>
      </div>
    </div>
  );
}
