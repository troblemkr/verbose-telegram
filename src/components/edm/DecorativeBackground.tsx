export function DecorativeBackground() {
  return (
    <div className="absolute inset-0 overflow-hidden pointer-events-none">
      {/* Animated gradient blobs */}
      <div className="absolute -top-24 -right-24 w-96 h-96 bg-gradient-to-br from-coral-500/20 to-violet-500/20 rounded-full blur-3xl animate-pulse" 
           style={{ animationDuration: '4s' }} />
      <div className="absolute top-1/3 -left-32 w-80 h-80 bg-gradient-to-tr from-violet-500/15 to-coral-500/15 rounded-full blur-3xl animate-pulse" 
           style={{ animationDuration: '6s', animationDelay: '1s' }} />
      <div className="absolute -bottom-24 right-1/4 w-64 h-64 bg-gradient-to-tl from-coral-500/10 to-violet-500/10 rounded-full blur-3xl animate-pulse" 
           style={{ animationDuration: '5s', animationDelay: '2s' }} />
      
      {/* Grid pattern */}
      <div className="absolute inset-0 opacity-[0.03]"
           style={{
             backgroundImage: `linear-gradient(rgba(0,0,0,0.5) 1px, transparent 1px), 
                               linear-gradient(90deg, rgba(0,0,0,0.5) 1px, transparent 1px)`,
             backgroundSize: '40px 40px'
           }} />
      
      {/* Decorative dots */}
      <div className="absolute top-20 right-20 w-2 h-2 bg-coral-500 rounded-full opacity-40" />
      <div className="absolute top-32 right-32 w-1.5 h-1.5 bg-violet-500 rounded-full opacity-40" />
      <div className="absolute top-40 right-16 w-1 h-1 bg-coral-500 rounded-full opacity-40" />
      
      <div className="absolute bottom-32 left-20 w-2 h-2 bg-violet-500 rounded-full opacity-40" />
      <div className="absolute bottom-40 left-32 w-1.5 h-1.5 bg-coral-500 rounded-full opacity-40" />
    </div>
  );
}
