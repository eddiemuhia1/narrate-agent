import { useState } from 'react'
import './App.css'

const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

export default function App() {
  const [selectedFile, setSelectedFile] = useState(null)
  const [scanning, setScanning] = useState(false)
  const [bookData, setBookData] = useState(null)
  const [converting, setConverting] = useState({})
  const [audioUrls, setAudioUrls] = useState({})
  const [error, setError] = useState('')

  async function handleUploadAndScan(e) {
    e.preventDefault()
    if (!selectedFile) return

    setScanning(true)
    setError('')
    setBookData(null)
    setAudioUrls({})

    const formData = new FormData()
    formData.append('file', selectedFile)

    try {
      const res = await fetch(`${API_BASE}/api/scan`, {
        method: 'POST',
        body: formData,
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Failed to scan PDF')
      setBookData(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setScanning(false)
    }
  }

  async function handleConvertChapter(chapter) {
    const chNum = chapter.chapter_number
    setConverting((prev) => ({ ...prev, [chNum]: true }))
    setError('')

    try {
      const res = await fetch(`${API_BASE}/api/convert`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          pdf_path: bookData.pdf_path,
          chapter_number: chNum,
          title: chapter.title,
          start_page: chapter.start_page,
          end_page: chapter.end_page,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Conversion failed')

      setAudioUrls((prev) => ({
        ...prev,
        [chNum]: `${API_BASE}${data.audio_url}`,
      }))
    } catch (err) {
      setError(err.message)
    } finally {
      setConverting((prev) => ({ ...prev, [chNum]: false }))
    }
  }

  return (
    <div className="container">
      <header className="hero">
        <h1>Narrate-Agent</h1>
        <p>Upload any PDF novel to detect chapters and generate multi-voice audiobooks.</p>
      </header>

      <form className="upload-card" onSubmit={handleUploadAndScan}>
        <input
          type="file"
          accept=".pdf"
          onChange={(e) => setSelectedFile(e.target.files[0])}
        />
        <button type="submit" disabled={!selectedFile || scanning}>
          {scanning ? 'Scanning Chapters...' : 'Scan Book'}
        </button>
      </form>

      {error && <div className="error-banner">{error}</div>}

      {bookData && (
        <section className="book-section">
          <h2>{bookData.book_title}</h2>
          <p className="subtitle">{bookData.chapters.length} chapters detected</p>

          <div className="chapter-list">
            {bookData.chapters.map((ch) => {
              const isBusy = converting[ch.chapter_number]
              const audioUrl = audioUrls[ch.chapter_number]

              return (
                <div key={ch.chapter_number} className="chapter-card">
                  <div className="chapter-info">
                    <span className="badge">Chapter {ch.chapter_number}</span>
                    <h3>{ch.title}</h3>
                    <span className="pages">
                      Pages {ch.start_page}–{ch.end_page}
                    </span>
                  </div>

                  <div className="chapter-actions">
                    {!audioUrl ? (
                      <button
                        onClick={() => handleConvertChapter(ch)}
                        disabled={isBusy}
                      >
                        {isBusy ? 'Generating Audio (~45s)...' : 'Generate MP3'}
                      </button>
                    ) : (
                      <div className="player-box">
                        <audio controls src={audioUrl} />
                        <a
                          href={audioUrl}
                          download
                          target="_blank"
                          rel="noreferrer"
                          className="download-link"
                        >
                          Download MP3
                        </a>
                      </div>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </section>
      )}
    </div>
  )
}