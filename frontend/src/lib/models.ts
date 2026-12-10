import type { Mode } from '../components/ModeSwitch'
import type { Provider } from './api'

/** A provider's name for this mode: Hugging Face makes videos with Wan but edits with Qwen. */
export function modelLabel(provider: Provider, mode: Mode): string {
  return (mode === 'edit' ? provider.image_edit?.label : null) ?? provider.label
}
