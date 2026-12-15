/**
 * MedClarity brand mark — geometry from `.assets/brand-mark/master.svg` and its dark variant.
 * Colours come through theme tokens so the mark follows light and dark modes (branding.md).
 */
export interface BrandMarkProps {
  className?: string;
  /** Decorative when adjacent text already names the product, e.g. the App header wordmark. */
  decorative?: boolean;
}

export function BrandMark({ className, decorative = false }: BrandMarkProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 128 128"
      fill="none"
      className={className}
      role={decorative ? undefined : 'img'}
      aria-label={decorative ? undefined : 'MedClarity mark'}
      aria-hidden={decorative ? true : undefined}
      focusable="false"
    >
      <path
        d="M64 16C35.281 16 12 36.595 12 62c0 12.186 5.349 23.268 14.076 31.49L21.5 110.5a3 3 0 0 0 3.92 3.553l18.39-6.956C50.068 109.002 56.88 110 64 110c28.719 0 52-20.595 52-46S92.719 16 64 16Z"
        className="fill-primary-100 stroke-primary-700"
        strokeWidth={6.5}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path d="M64 22.5c24.6 0 44.5 17.685 44.5 39.5S88.6 101.5 64 101.5V22.5Z" className="fill-brand-accent" />
      <path
        d="M40 48v28M26 62h28"
        className="stroke-primary-700"
        strokeWidth={8}
        strokeLinecap="round"
      />
      <path d="M76 52v20" className="stroke-primary-500" strokeWidth={7.5} strokeLinecap="round" />
      <path
        d="M88 43v38"
        className="stroke-primary-700"
        strokeWidth={7.5}
        strokeLinecap="round"
      />
      <path
        d="M100 55v14"
        className="stroke-primary-500"
        strokeWidth={7.5}
        strokeLinecap="round"
      />
    </svg>
  );
}
