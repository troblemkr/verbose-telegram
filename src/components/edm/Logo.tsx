export function Logo() {
  return (
    <div className="flex items-center gap-3">
      <svg width="44" height="44" viewBox="0 0 44 44" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect width="44" height="44" rx="10" fill="#FF3B30"/>
        <path d="M22 11L30 16.5V27.5L22 33L14 27.5V16.5L22 11Z" fill="white" fillOpacity="0.95"/>
        <circle cx="22" cy="22" r="5" fill="#FF3B30"/>
      </svg>
      <div className="flex flex-col leading-none">
        <span className="text-2xl tracking-tight text-slate-900">Velocity</span>
        <span className="text-sm text-slate-500">Mobile</span>
      </div>
    </div>
  );
}
