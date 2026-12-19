/**
 * How to get the best result, for each part of Zuri. Kept in one place so the
 * advice stays consistent and is easy to improve as we learn what works.
 */

export interface Tip {
  /** A few words, shown in bold. */
  title: string
  text: string
}

/** Animate: image to video (Wan 2.2, Grok Imagine). */
export const ANIMATE_TIPS: Tip[] = [
  {
    title: 'Start sharp.',
    text: 'Every frame is built from your photo, so blur, noise and odd crops stay in. Use the biggest, clearest one you have.',
  },
  {
    title: 'Describe the movement, not the picture.',
    text: 'The AI can already see the photo. Say what moves and how: "she turns her head slowly and smiles".',
  },
  {
    title: 'Say what the camera does.',
    text: '"Camera stays still", "slow push in" or "slow pan left". Left out, the camera may drift on its own.',
  },
  {
    title: 'One or two actions per clip.',
    text: 'Short clips (2–5 s) hold together best. Use Extend on a good result to carry on.',
  },
  {
    title: 'Refine with the seed.',
    text: 'Found a good take? Reuse its seed and change only a few words, so the rest stays the same.',
  },
]

/** Edit image (Qwen Image Edit, Grok Imagine). */
export const EDIT_TIPS: Tip[] = [
  {
    title: 'Say what to change and what to keep.',
    text: '"Make the jacket red leather. Keep the face, hair and pose the same."',
  },
  {
    title: 'One change at a time.',
    text: 'Edit the result again for the next change. Small steps stay accurate; five changes at once usually miss some.',
  },
  {
    title: 'Be precise about style.',
    text: '"Watercolour with soft edges on white paper" works better than "make it artistic".',
  },
  {
    title: 'New shots of a character:',
    text: 'describe the framing ("full body, facing the camera") and say to keep the same face, hair, body and clothes.',
  },
]

/** Replace character: the two things it can do. */
export const REPLACE_MODES = [
  {
    id: 'swap' as const,
    label: 'Swap into the scene',
    detail: "Your character takes the person's place. The clip's background and light stay.",
  },
  {
    id: 'motion' as const,
    label: 'Copy the moves',
    detail: "Your photo comes to life with the clip's moves and expressions, in the photo's own setting.",
  },
]

/** What makes a good scene clip for Replace character. */
export const SCENE_TIPS: Tip[] = [
  {
    title: 'One person, in view the whole time,',
    text: 'not cut off by the edges of the frame. With several people, the AI may swap the wrong one.',
  },
  {
    title: 'Steady camera, clear movement.',
    text: 'Fast spins, motion blur and quick cuts are where it goes wrong. Walking, talking and dancing work well.',
  },
  {
    title: 'Face visible and lit.',
    text: 'The expressions come from the face, so keep hands, hair and sunglasses off it.',
  },
  {
    title: 'A similar build and outfit shape.',
    text: 'A long coat or dress swapped onto someone in shorts looks odd. The closer the body shapes, the cleaner the swap.',
  },
  {
    title: 'Pick the best seconds.',
    text: '5 s is a good first try (up to 15 s on your GPU; longer takes longer). Use Start to skip to the good part.',
  },
]

/** What makes a good character photo for Replace character. */
export const PHOTO_TIPS: Tip[] = [
  {
    title: 'One person, one view.',
    text: 'Not a character sheet or a grid of angles: the AI copies everything in the photo, so it needs exactly one.',
  },
  {
    title: 'Match the framing.',
    text: 'A full-body photo for a full-body clip, waist-up for a waist-up clip. The same shape (portrait or landscape) helps too.',
  },
  {
    title: 'Facing the camera, arms a little away from the body,',
    text: 'with nothing covering the face or hands. The AI has to guess whatever it can\'t see.',
  },
  {
    title: 'Plain background, even light, sharp.',
    text: 'At least 768 px on the short side. No filters or beauty mode.',
  },
  {
    title: 'Dressed for the video.',
    text: 'The character keeps the clothes, hair and accessories in the photo.',
  },
]

/** Under a finished Replace character result: what to change when it isn't right. */
export const REPLACE_FIXES: Tip[] = [
  {
    title: "The face doesn't look like the character:",
    text: 'use a sharper photo where the face is bigger and facing the camera, and a clip where the face stays visible.',
  },
  {
    title: 'The body warps or melts:',
    text: 'try a shorter clip, slower movement, or a clip where the person never leaves the frame.',
  },
  {
    title: 'Clothes or hair are wrong:',
    text: 'the photo decides them. Use a photo that shows the whole outfit, and a clip person with a similar outfit shape.',
  },
  {
    title: "It looks pasted on:",
    text: 'pick a photo with soft, even light. Strong shadows in the photo fight the scene\'s light.',
  },
  {
    title: 'Blurry:',
    text: 'Medium quality is sharper, and Upscale can redraw detail afterwards. Better GPUs will lift this the most.',
  },
]

/** Pixel thresholds for the automatic checks. */
export const MIN_SCENE_SHORT_SIDE = 360
export const GOOD_PHOTO_SHORT_SIDE = 768
export const MIN_PHOTO_SHORT_SIDE = 512
export const STEADY_SECONDS = 5

/** MiniMax H3 on your own GPU: it wants MiniMax's structured prompt format (Zuri adds it to plain words). */
export const H3_TIPS: Tip[] = [
  {
    title: 'Just say what happens.',
    text: 'Zuri\'s prompt writer looks at your photo and turns your words into a detailed H3 prompt: what the body does second by second, real-speed motion, the camera and the sound. "She runs up the hill and back down" is enough.',
  },
  {
    title: 'Say how fast and how much.',
    text: 'Words like "quickly", "three times", "sprints", "jumps high" make the motion match what you mean. Add "Sound: ..." or "Music: ..." to choose the audio.',
  },
  {
    title: 'Make 2-4 takes and keep the best.',
    text: 'That\'s what people posting great clips do. Each take is a different variation of the same idea.',
  },
  {
    title: 'Writing it all yourself?',
    text: 'A prompt over 900 characters, or one already in H3\'s format, is used exactly as you wrote it. The template below gets another AI to write one.',
  },
  {
    title: 'Best is the default.',
    text: 'Best takes about 5 min. To try ideas faster, switch to Quick in Settings (about 2 min), then reuse the seed of one you like on Best.',
  },
]

/** Pasted into another AI, which then writes an H3 prompt for Zuri. */
export const H3_PROMPT_TEMPLATE = `You write video prompts for MiniMax H3, an image-to-video model. I give it one starting photo (called <Picture 1>) and your prompt. Ask me to describe or upload the photo and say what should happen, then reply with ONLY the prompt, in exactly this format and under 1,800 characters:

For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] <one rich paragraph: the visual style (e.g. "Live-action, cinematic" or "3D CG"), who is in the shot and what they look like, exactly what each person does from start to finish, facial expressions, how the camera moves (e.g. "the camera pushes in with small amplitude at slow speed", "the camera holds a static shot"), lighting and mood. Spoken lines go inside the action as: (S1) says <d>[English] the words</d>.>

overall_soundscape: <the sounds you hear: footsteps, wind, room tone, voices>

non_diegetic_music: <background music style, or N/A>

Rules: describe motion over time, not just the picture. Keep the people and setting the same as in the photo. One shot only. No lists, no headings other than the three field names.`
