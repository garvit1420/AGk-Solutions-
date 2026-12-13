/** Document illustrations for the "What to build today?" cards. */

export function IdCardIllustration() {
  return (
    <svg viewBox="0 0 220 150" className="h-full w-full" aria-hidden>
      <path d="M110 4v30" stroke="#818cf8" strokeWidth="6" strokeLinecap="round" />
      <rect x="99" y="28" width="22" height="12" rx="3" fill="#c7d2fe" />
      <g transform="rotate(-6 110 92)">
        <rect x="58" y="36" width="104" height="110" rx="12" fill="#fff" stroke="#e0e7ff" strokeWidth="1.5" />
        <path d="M58 48a12 12 0 0 1 12-12h80a12 12 0 0 1 12 12v22H58V48Z" fill="url(#idg)" />
        <circle cx="72" cy="50" r="7" fill="#fbbf24" />
        <rect x="84" y="45" width="52" height="5" rx="2.5" fill="#fff" opacity=".9" />
        <rect x="84" y="54" width="34" height="3.5" rx="1.75" fill="#fff" opacity=".6" />
        <rect x="92" y="62" width="36" height="42" rx="7" fill="#e0e7ff" stroke="#fff" strokeWidth="3" />
        <circle cx="110" cy="79" r="8" fill="#a5b4fc" />
        <path d="M96 103c2-9 8-13 14-13s12 4 14 13" fill="#a5b4fc" />
        <rect x="80" y="112" width="60" height="5.5" rx="2.75" fill="#312e81" />
        <rect x="90" y="122" width="40" height="3.5" rx="1.75" fill="#818cf8" />
        <rect x="58" y="134" width="104" height="12" rx="0" fill="#eef2ff" />
      </g>
      <defs>
        <linearGradient id="idg" x1="58" y1="36" x2="162" y2="70">
          <stop stopColor="#4338ca" />
          <stop offset="1" stopColor="#7c3aed" />
        </linearGradient>
      </defs>
    </svg>
  )
}

export function AdmitCardIllustration() {
  return (
    <svg viewBox="0 0 220 150" className="h-full w-full" aria-hidden>
      <g transform="rotate(3 110 80)">
        <rect x="30" y="18" width="160" height="120" rx="10" fill="#fff" stroke="#ccfbf1" strokeWidth="1.5" />
        <circle cx="50" cy="38" r="9" fill="#14b8a6" />
        <rect x="64" y="31" width="80" height="6" rx="3" fill="#134e4a" />
        <rect x="64" y="41" width="52" height="4" rx="2" fill="#5eead4" />
        <rect x="30" y="54" width="160" height="10" fill="#f0fdfa" />
        <rect x="70" y="57" width="80" height="4" rx="2" fill="#0d9488" />
        <rect x="42" y="72" width="40" height="4" rx="2" fill="#99f6e4" />
        <rect x="88" y="72" width="54" height="4" rx="2" fill="#134e4a" />
        <rect x="42" y="81" width="40" height="4" rx="2" fill="#99f6e4" />
        <rect x="88" y="81" width="44" height="4" rx="2" fill="#134e4a" />
        <rect x="152" y="68" width="26" height="30" rx="4" fill="#ccfbf1" />
        <circle cx="165" cy="80" r="6" fill="#5eead4" />
        <path d="M155 97c1.5-6 5-9 10-9s8.5 3 10 9" fill="#5eead4" />
        <g fill="none" stroke="#99f6e4">
          <rect x="42" y="104" width="136" height="24" rx="3" />
          <path d="M42 112h136M42 120h136M86 104v24M132 104v24" />
        </g>
      </g>
      <circle cx="176" cy="126" r="15" fill="none" stroke="#f43f5e" strokeWidth="2.5" opacity=".7" />
      <path d="m169 126 5 5 9-10" fill="none" stroke="#f43f5e" strokeWidth="2.5" strokeLinecap="round" opacity=".7" />
    </svg>
  )
}

export function ResultIllustration() {
  return (
    <svg viewBox="0 0 220 150" className="h-full w-full" aria-hidden>
      <rect x="44" y="14" width="118" height="132" rx="10" fill="#fff" stroke="#fde68a" strokeWidth="1.5" transform="rotate(-4 103 80)" />
      <g transform="rotate(2 120 80)">
        <rect x="58" y="10" width="118" height="132" rx="10" fill="#fff" stroke="#fde68a" strokeWidth="1.5" />
        <rect x="72" y="24" width="62" height="6" rx="3" fill="#78350f" />
        <rect x="72" y="34" width="40" height="4" rx="2" fill="#fbbf24" />
        {[0, 1, 2, 3].map((i) => (
          <g key={i}>
            <rect x="72" y={52 + i * 12} width="46" height="4.5" rx="2.25" fill="#fde68a" />
            <rect x="134" y={52 + i * 12} width="28" height="4.5" rx="2.25" fill="#92400e" opacity={0.55 + i * 0.1} />
          </g>
        ))}
        <rect x="72" y="106" width="8" height="22" rx="2" fill="#fcd34d" />
        <rect x="84" y="98" width="8" height="30" rx="2" fill="#f59e0b" />
        <rect x="96" y="112" width="8" height="16" rx="2" fill="#fcd34d" />
        <rect x="108" y="92" width="8" height="36" rx="2" fill="#d97706" />
      </g>
      <circle cx="168" cy="108" r="22" fill="url(#rg)" />
      <text x="168" y="116" textAnchor="middle" fontSize="21" fontWeight="800" fill="#fff" fontFamily="Geist Variable, sans-serif">
        A1
      </text>
      <defs>
        <linearGradient id="rg" x1="146" y1="86" x2="190" y2="130">
          <stop stopColor="#f59e0b" />
          <stop offset="1" stopColor="#ea580c" />
        </linearGradient>
      </defs>
    </svg>
  )
}
