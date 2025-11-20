import { useState } from "react";
import { Button } from "./components/ui/button";
import { VASCard } from "./components/edm/VASCard";
import { Logo } from "./components/edm/Logo";
import { ImageWithFallback } from "./components/figma/ImageWithFallback";

// Mock data structure - this would be injected from your generation engine
interface EDMData {
  firstName: string;
  discount: number;
  productName: string;
  valueProp: string;
  primaryCTAText: string;
  primaryCTALink: string;
  secondaryCTAText: string;
  secondaryCTALink: string;
  expiryDate: string;
  heroImage: string;
  heroAltText: string;
  vasArray: Array<{
    id: string;
    logo: string;
    name: string;
    benefit: string;
  }>;
  unsubscribeLink: string;
}

// Example data - Singapore gamer persona
const mockData: EDMData = {
  firstName: "Wei Ming",
  discount: 40,
  productName: "Ultra 5G Gaming Plan",
  valueProp:
    "Unlock zero-lag gaming with our Ultra 5G network. Stream, battle, and dominate with unlimited data and priority bandwidth designed for serious gamers.",
  primaryCTAText: "Get Gaming Plan",
  primaryCTALink: "#activate",
  secondaryCTAText: "View All Plans",
  secondaryCTALink: "#plans",
  expiryDate: "30 Nov 2025",
  heroImage: "https://images.unsplash.com/photo-1725429454419-5a078cb21552?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHx5b3VuZyUyMGFzaWFuJTIwZ2FtZXIlMjBleGNpdGVkfGVufDF8fHx8MTc2MzM2NjI0N3ww&ixlib=rb-4.1.0&q=80&w=1080",
  heroAltText: "Young Singaporean gamer enjoying ultra-fast 5G mobile gaming",
  vasArray: [
    {
      id: "1",
      logo: "https://images.unsplash.com/photo-1761044590997-6d3860410cbe?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxzdHJlYW1pbmclMjB2aWRlbyUyMHNlcnZpY2V8ZW58MXx8fHwxNzYzMzY2MjQ3fDA&ixlib=rb-4.1.0&q=80&w=1080",
      name: "Gaming Streaming Bundle",
      benefit: "Free Twitch Turbo + 6 months Discord Nitro",
    },
    {
      id: "2",
      logo: "https://images.unsplash.com/photo-1667984390553-7f439e6ae401?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxjbG91ZCUyMGJhY2t1cCUyMHRlY2hub2xvZ3l8ZW58MXx8fHwxNzYzMzY2MjQ4fDA&ixlib=rb-4.1.0&q=80&w=1080",
      name: "Cloud Game Library",
      benefit: "500GB cloud storage for game saves and clips",
    },
    {
      id: "3",
      logo: "https://images.unsplash.com/photo-1762340916350-ad5a3d620c16?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxjeWJlcnNlY3VyaXR5JTIwcHJvdGVjdGlvbnxlbnwxfHx8fDE3NjMzMDM3MzJ8MA&ixlib=rb-4.1.0&q=80&w=1080",
      name: "DDoS Protection",
      benefit: "Enterprise-grade protection against gaming attacks",
    },
  ],
  unsubscribeLink: "#unsubscribe",
};

export default function App() {
  const [data] = useState<EDMData>(mockData);
  const [isDesktopView, setIsDesktopView] = useState(false);

  return (
    <div className="min-h-screen bg-neutral-100">
      {/* View Toggle */}
      <div className="sticky top-0 z-50 bg-slate-900 text-white px-6 py-3 flex items-center justify-center gap-4 border-b border-slate-700">
        <span className="text-sm">Preview Mode:</span>
        <div className="flex gap-2">
          <button
            onClick={() => setIsDesktopView(false)}
            className={`px-4 py-1.5 text-sm rounded-lg transition-colors ${
              !isDesktopView 
                ? 'bg-white text-slate-900' 
                : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
            }`}
          >
            Mobile (600px)
          </button>
          <button
            onClick={() => setIsDesktopView(true)}
            className={`px-4 py-1.5 text-sm rounded-lg transition-colors ${
              isDesktopView 
                ? 'bg-white text-slate-900' 
                : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
            }`}
          >
            Desktop (1200px)
          </button>
        </div>
      </div>

      {/* Email Container */}
      <div className={`${isDesktopView ? 'max-w-[1200px]' : 'max-w-[600px]'} mx-auto bg-white transition-all duration-300`}>
        
        {/* 1. Logo */}
        <header className="px-6 py-5 bg-white flex justify-center">
          <Logo />
        </header>

        {/* 2. Hero Masthead - Graphic/visual section */}
        <section className="bg-gradient-to-br from-slate-900 via-slate-800 to-red-900 px-0">
          {/* Hero Image - Persona driven */}
          <div className="relative w-full" style={{ aspectRatio: '2/1' }}>
            <ImageWithFallback
              src={data.heroImage}
              alt={data.heroAltText}
              className="w-full h-full object-cover object-center"
            />
          </div>
        </section>

        {/* 3. Greeting + 4. Offer + 5. Value Prop + 6. CTAs - Clean white section */}
        <section className="bg-white px-6 py-8">
          {/* 3. Greeting (Dynamic) */}
          <p className="text-base font-normal text-slate-600 mb-6">Hi {data.firstName},</p>
          
          {/* 4. Offer Highlight (Dynamic - Action Factory) */}
          <h1 className="text-4xl font-black text-slate-900 mb-6 leading-tight">
            Get <span className="text-red-600">{data.discount}% Off</span> Our Premium 5G Gaming Plan
          </h1>
          
          {/* 5. Value Prop (AI-generated) */}
          <p className="text-base font-normal text-slate-700 mb-8 leading-relaxed">
            {data.valueProp}
          </p>
          
          {/* 6. Primary CTA */}
          <div className="mb-3">
            <Button
              asChild
              className="w-full bg-red-600 hover:bg-red-700 text-white font-semibold text-base h-14 rounded-xl"
            >
              <a href={data.primaryCTALink}>{data.primaryCTAText}</a>
            </Button>
          </div>

          {/* Secondary CTA */}
          <div>
            <Button
              asChild
              variant="outline"
              className="w-full border-2 border-red-600 text-red-600 hover:bg-red-50 font-semibold text-base h-14 rounded-xl"
            >
              <a href={data.secondaryCTALink}>{data.secondaryCTAText}</a>
            </Button>
          </div>
        </section>

        {/* 7. VAS Grid (Dynamic - Action Factory) */}
        <section className="bg-slate-50 px-6 py-10">
          <p className="text-xs font-semibold uppercase tracking-wide text-red-600 mb-3 text-center">INCLUDED BENEFITS</p>
          <h2 className="text-2xl font-bold text-slate-900 mb-8 text-center">Premium Gaming Perks</h2>
          
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {data.vasArray.slice(0, 3).map((vas) => (
              <VASCard
                key={vas.id}
                logo={vas.logo}
                name={vas.name}
                benefit={vas.benefit}
              />
            ))}
          </div>
        </section>

        {/* 8. Urgency Trigger (Dynamic - Action Factory) */}


        {/* 9. Footer (Locked) */}
        <footer className="bg-white px-6 py-8 border-t border-slate-200">
          <div className="text-center space-y-4">
            {/* T&Cs and Unsubscribe */}
            <div className="flex justify-center gap-6 text-xs text-slate-500">
              <a href="#terms" className="hover:text-slate-900">Terms & Conditions</a>
              <a href="#privacy" className="hover:text-slate-900">Privacy Policy</a>
              <a href={data.unsubscribeLink} className="hover:text-slate-900">Unsubscribe</a>
            </div>
            
            {/* Address/compliance */}
            <p className="text-xs text-slate-400">
              Velocity Mobile Pte Ltd • 1 Marina Boulevard, Singapore 018989
            </p>
            
            <p className="text-xs text-slate-400">
              You're receiving this email because you subscribed to Velocity updates
            </p>
            
            {/* Social icons */}
            <div className="flex justify-center gap-4 pt-2">
              <a href="#facebook" className="w-8 h-8 rounded-full bg-slate-100 hover:bg-slate-200 flex items-center justify-center text-slate-600 transition-colors" aria-label="Facebook">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M24 12.073c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.99 4.388 10.954 10.125 11.854v-8.385H7.078v-3.47h3.047V9.43c0-3.007 1.792-4.669 4.533-4.669 1.312 0 2.686.235 2.686.235v2.953H15.83c-1.491 0-1.956.925-1.956 1.874v2.25h3.328l-.532 3.47h-2.796v8.385C19.612 23.027 24 18.062 24 12.073z"/>
                </svg>
              </a>
              <a href="#twitter" className="w-8 h-8 rounded-full bg-slate-100 hover:bg-slate-200 flex items-center justify-center text-slate-600 transition-colors" aria-label="Twitter">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/>
                </svg>
              </a>
              <a href="#instagram" className="w-8 h-8 rounded-full bg-slate-100 hover:bg-slate-200 flex items-center justify-center text-slate-600 transition-colors" aria-label="Instagram">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M12 2.163c3.204 0 3.584.012 4.85.07 3.252.148 4.771 1.691 4.919 4.919.058 1.265.069 1.645.069 4.849 0 3.205-.012 3.584-.069 4.849-.149 3.225-1.664 4.771-4.919 4.919-1.266.058-1.644.07-4.85.07-3.204 0-3.584-.012-4.849-.07-3.26-.149-4.771-1.699-4.919-4.92-.058-1.265-.07-1.644-.07-4.849 0-3.204.013-3.583.07-4.849.149-3.227 1.664-4.771 4.919-4.919 1.266-.057 1.645-.069 4.849-.069zM12 0C8.741 0 8.333.014 7.053.072 2.695.272.273 2.69.073 7.052.014 8.333 0 8.741 0 12c0 3.259.014 3.668.072 4.948.2 4.358 2.618 6.78 6.98 6.98C8.333 23.986 8.741 24 12 24c3.259 0 3.668-.014 4.948-.072 4.354-.2 6.782-2.618 6.979-6.98.059-1.28.073-1.689.073-4.948 0-3.259-.014-3.667-.072-4.947-.196-4.354-2.617-6.78-6.979-6.98C15.668.014 15.259 0 12 0zm0 5.838a6.162 6.162 0 100 12.324 6.162 6.162 0 000-12.324zM12 16a4 4 0 110-8 4 4 0 010 8zm6.406-11.845a1.44 1.44 0 100 2.881 1.44 1.44 0 000-2.881z"/>
                </svg>
              </a>
            </div>
          </div>
        </footer>

      </div>
    </div>
  );
}
