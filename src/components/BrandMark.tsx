export function BrandMark() {
  return (
    <span className="inline-flex items-center gap-2.5 whitespace-nowrap shrink-0">
      <svg
        width="22"
        height="22"
        viewBox="0 0 24 24"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        <rect x="2" y="2" width="20" height="20" rx="5" fill="#172235" stroke="#283A57" strokeWidth="1.25" />
        <path
          d="M6.5 16.5L10 11L13.5 13.5L17.5 7.5"
          stroke="#00D4FF"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="17.5" cy="7.5" r="1.5" fill="#00D4FF" />
      </svg>
      <span className="text-[15px] font-semibold tracking-tight text-white">MoR Copilot</span>
    </span>
  );
}
