import { useId, type InputHTMLAttributes } from "react";

type Props = InputHTMLAttributes<HTMLInputElement> & { label: string; error?: string };

// Etiketli girdi. Hata varsa girdiye bağlanır; ekran okuyucu ikisini birlikte okur.
export function Field({ label, error, ...props }: Props) {
  const id = useId();
  return (
    <div className="ui-field">
      <label htmlFor={id}>{label}</label>
      <input id={id} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-hata` : undefined} {...props} />
      {error && (
        <p id={`${id}-hata`} role="alert" className="ui-field__error">
          {error}
        </p>
      )}
    </div>
  );
}
