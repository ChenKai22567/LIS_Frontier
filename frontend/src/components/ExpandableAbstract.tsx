'use client';

/**
 * 首页卡片摘要的渐进式展开组件。
 *
 * 组件始终只接收并渲染当前界面语言选中的一份摘要：折叠态由 CSS 保留三行，
 * 展开态仅移除截断。这样不会复制前三行，也不会在中文摘要后额外追加英文摘要。
 */
import { useId, useLayoutEffect, useRef, useState } from 'react';
import { ChevronDownIcon, ChevronUpIcon } from '@heroicons/react/24/outline';

type ExpandableAbstractProps = {
  text: string;
  expandLabel: string;
  collapseLabel: string;
};

export function ExpandableAbstract({ text, expandLabel, collapseLabel }: ExpandableAbstractProps) {
  const contentId = useId();
  const paragraphRef = useRef<HTMLParagraphElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [canExpand, setCanExpand] = useState(false);

  useLayoutEffect(() => {
    const paragraph = paragraphRef.current;
    if (!paragraph || expanded) return;

    let active = true;
    let animationFrame = 0;
    const measureOverflow = () => {
      window.cancelAnimationFrame(animationFrame);
      animationFrame = window.requestAnimationFrame(() => {
        if (!active) return;
        // 容许 1px 子像素误差，避免不同浏览器字体栅格化导致短摘要误显按钮。
        setCanExpand(paragraph.scrollHeight > paragraph.clientHeight + 1);
      });
    };

    // 卡片宽度会随响应式布局变化；ResizeObserver 比 window.resize 更贴近真实容器。
    const observer = new ResizeObserver(measureOverflow);
    observer.observe(paragraph);
    measureOverflow();

    // Webfont 替换会改变换行点，字体就绪后再测一次可避免错误保留/隐藏按钮。
    void document.fonts?.ready.then(() => {
      if (active) measureOverflow();
    });

    return () => {
      active = false;
      observer.disconnect();
      window.cancelAnimationFrame(animationFrame);
    };
  }, [expanded, text]);

  return (
    <div className="relative mt-3">
      <p
        ref={paragraphRef}
        id={contentId}
        className={`${expanded ? '' : 'line-clamp-3'} text-sm leading-6 text-neutral-600 dark:text-neutral-500`}
      >
        {text}
        {expanded && canExpand && (
          <button
            type="button"
            onClick={() => setExpanded(false)}
            className="abstract-toggle abstract-toggle-expanded"
            aria-expanded="true"
            aria-controls={contentId}
            aria-label={collapseLabel}
            title={collapseLabel}
          >
            <ChevronUpIcon aria-hidden="true" />
          </button>
        )}
      </p>
      {!expanded && canExpand && (
        <button
          type="button"
          onClick={() => setExpanded(true)}
          className="abstract-toggle abstract-toggle-collapsed"
          aria-expanded="false"
          aria-controls={contentId}
          aria-label={expandLabel}
          title={expandLabel}
        >
          <span aria-hidden="true">…</span>
          <ChevronDownIcon aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
