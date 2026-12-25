export function ErrorText({ message }: { message: string }) {
  return message ? <p role="alert" className="text-sm text-rose-400">{message}</p> : null;
}
