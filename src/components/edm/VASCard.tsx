import { Card } from "../ui/card";

interface VASCardProps {
  logo: string;
  name: string;
  benefit: string;
}

export function VASCard({ logo, name, benefit }: VASCardProps) {
  return (
    <div className="bg-white rounded-xl overflow-hidden border border-slate-200 hover:border-slate-300 transition-colors">
      <div className="aspect-[4/3] bg-slate-100 overflow-hidden">
        <img
          src={logo}
          alt={`${name} logo`}
          className="w-full h-full object-cover"
        />
      </div>
      <div className="p-4">
        <h3 className="mb-1 text-slate-900">{name}</h3>
        <p className="text-sm text-slate-600">{benefit}</p>
      </div>
    </div>
  );
}
