import { defineCollection, z } from 'astro:content';
import { glob } from 'astro/loaders';

/**
 * 文章集合：所有 Markdown 文章放在 src/content/blog/ 下。
 * 文件名（不含扩展名）即文章 slug。
 *
 * 内容类型（type）：
 *  - essay 随笔：按时间归档
 *  - note  笔记：按标签 / 分类归档
 */
const blog = defineCollection({
  loader: glob({ pattern: '**/[^_]*.md', base: './src/content/blog' }),
  schema: z.object({
    title: z.string(),
    description: z.string().default(''),
    pubDate: z.coerce.date(),
    updatedDate: z.coerce.date().optional(),
    type: z.enum(['essay', 'note']).default('essay'),
    category: z.string().optional(),
    tags: z.array(z.string()).default([]),
    featured: z.boolean().default(false),
    cover: z.string().optional(),
    draft: z.boolean().default(false),
    /** 朋友圈式随笔扩展字段 */
    mood: z.string().optional(),
    location: z.string().optional(),
    images: z.array(z.string()).default([]),
    music: z
      .object({
        title: z.string(),
        artist: z.string().default(''),
        cover: z.string().optional(),
        /** 音频直链（如 Cloudflare R2 / 七牛云 mp3/m4a，零 VIP 限制） */
        src: z.string().optional(),
        /** 网易云单曲 ID（自动经 Meting 解析播放） */
        neteaseId: z.string().optional(),
        /** B 站视频 BV 号（点击展开迷你播放器在线听） */
        bvid: z.string().optional(),
        /** 分享这首歌时的一句话感言 */
        note: z.string().optional(),
      })
      .optional(),
  }),
});

export const collections = { blog };
