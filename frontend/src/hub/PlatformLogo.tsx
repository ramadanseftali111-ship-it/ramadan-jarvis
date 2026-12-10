// Brand logos via simple-icons (brand colour on a glass tile); lucide glyphs for generic/internal platforms; monogram otherwise.
import type { ComponentType } from "react";
import { SiFacebook, SiGoogleads, SiGooglesheets, SiInstagram, SiMeta, SiNotion, SiShopify, SiStripe, SiTiktok, SiWhatsapp, SiWoocommerce, SiYoutube } from "@icons-pack/react-simple-icons";
import { Globe, Monitor, Plug, Receipt, Truck, Users } from "lucide-react";

type IconC = ComponentType<{ size?: number; color?: string }>;
const BRANDS: Record<string, IconC> = {
  instagram: SiInstagram, facebook: SiFacebook, tiktok: SiTiktok, youtube: SiYoutube, whatsapp: SiWhatsapp, meta: SiMeta, googleads: SiGoogleads,
  shopify: SiShopify, woocommerce: SiWoocommerce, stripe: SiStripe, googlesheets: SiGooglesheets, notion: SiNotion,
};
const GLYPHS: Record<string, IconC> = { globe: Globe, truck: Truck, receipt: Receipt, users: Users, plug: Plug, monitor: Monitor };

export default function PlatformLogo({ icon, color, name, size = 44 }: { icon: string; color: string; name: string; size?: number }) {
  const Brand = BRANDS[icon];
  const Glyph = GLYPHS[icon];
  const inner = Math.round(size * 0.5);
  return (
    <span className="hc-logo" style={{ width: size, height: size, ["--brand" as string]: color }} aria-hidden data-testid={`platform-logo-${icon}`}>
      {Brand ? <Brand size={inner} color={color} /> : Glyph ? <Glyph size={inner} color={color} /> : <b style={{ color, fontSize: size * 0.34 }}>{name.slice(0, 2).toUpperCase()}</b>}
    </span>
  );
}
