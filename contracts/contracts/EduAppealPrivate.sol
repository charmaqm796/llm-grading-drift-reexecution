// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title EduAppealPrivate: EduAppeal with grades and AI scores stored as salted commitments
/// @dev   commit = keccak256(abi.encode(exam, answerId, value, salt)); the salt stays with the student and
///        the institution. Anyone given (value, salt) can check it with verifyGrade / verifyAIScore.
/// @notice No grade is official because a model produced it. A grade becomes official only through
///         a human: the grader who validates it, the reviewer who decides an appeal, or the admin
///         who decides an escalated appeal. The model's commitment (run configuration, output digest,
///         score) is evidence for that decision, so an appeal can be decided after the model is withdrawn.
contract EduAppealPrivate {
    enum State { None, AIGraded, Validated, Appealed, Escalated, Final }

    struct Exam {
        uint64 appealWindow;   // seconds after validation during which the student may appeal
        uint64 decisionTime;   // seconds after an appeal during which a reviewer must decide
        bool open;
    }

    struct Answer {
        State state;
        bool irreproducible;   // a re-execution digest submitted with the appeal differed from outputDigest
        bytes32 aiScoreCommit;
        bytes32 gradeCommit;   // official once state == Final
        uint64 validatedAt;
        uint64 appealedAt;
        address student;       // pseudonymous address
        address engine;
        address grader;
        bytes32 configHash;    // H(model repo + commit, prompt SHA-256, decoding settings, environment fields)
        bytes32 answerHash;    // the answer text stays off-chain
        bytes32 outputDigest;  // SHA-256 of a secret salt followed by the raw model output
    }

    uint8 public constant MAX_SCORE = 100;

    address public admin;
    address public pendingAdmin;
    mapping(address => bool) public isEngine;
    mapping(address => bool) public isGrader;
    mapping(address => bool) public isReviewer;
    mapping(bytes32 => bool) public configRegistered;
    mapping(bytes32 => bool) public configWithdrawn;
    mapping(bytes32 => Exam) public exams;
    mapping(bytes32 => Answer) private answers;

    error NotAdmin();
    error NotPendingAdmin();
    error NotEngine();
    error NotGrader();
    error NotReviewer();
    error NotStudent();
    error UnknownConfig();
    error ConfigWithdrawn();
    error ExamClosed();
    error BadState();
    error ScoreOutOfRange();
    error SameAsEngine();
    error SameAsGrader();
    error WindowClosed();
    error WindowOpen();
    error DecisionTimeOver();
    error DecisionTimeNotOver();
    error CannotUpholdIrreproducible();
    error ZeroAddress();

    event AdminTransferStarted(address indexed current, address indexed pending);
    event AdminTransferred(address indexed previous, address indexed current);
    event RoleSet(bytes32 indexed role, address indexed account, bool allowed);
    event ConfigRegistered(bytes32 indexed configHash);
    event ConfigWithdrawnEvt(bytes32 indexed configHash);
    event ExamOpened(bytes32 indexed exam, uint64 appealWindow, uint64 decisionTime);
    event AIGradeRecorded(bytes32 indexed exam, bytes32 indexed answerId, address indexed student,
                          bytes32 configHash, bytes32 answerHash, bytes32 outputDigest, bytes32 aiScoreCommit);
    event GradeValidated(bytes32 indexed exam, bytes32 indexed answerId, address grader, bytes32 gradeCommit);
    event AppealFiled(bytes32 indexed exam, bytes32 indexed answerId, uint8 reason, bytes32 claimedDigest, bool irreproducible);
    event AppealDecided(bytes32 indexed exam, bytes32 indexed answerId, address reviewer, bool upheld, bytes32 gradeCommit, uint8 reason);
    event AppealEscalated(bytes32 indexed exam, bytes32 indexed answerId);
    event EscalationDecided(bytes32 indexed exam, bytes32 indexed answerId, bytes32 gradeCommit, uint8 reason);
    event GradeFinalised(bytes32 indexed exam, bytes32 indexed answerId, bytes32 gradeCommit);

    bytes32 public constant ROLE_ENGINE = keccak256("ENGINE");
    bytes32 public constant ROLE_GRADER = keccak256("GRADER");
    bytes32 public constant ROLE_REVIEWER = keccak256("REVIEWER");

    modifier onlyAdmin() { if (msg.sender != admin) revert NotAdmin(); _; }

    constructor() { admin = msg.sender; emit AdminTransferred(address(0), msg.sender); }

    // ---- administration (two-step hand-over, as in EduChain) ----
    function transferAdmin(address newAdmin) external onlyAdmin {
        if (newAdmin == address(0)) revert ZeroAddress();
        pendingAdmin = newAdmin; emit AdminTransferStarted(admin, newAdmin);
    }
    function acceptAdmin() external {
        if (msg.sender != pendingAdmin) revert NotPendingAdmin();
        emit AdminTransferred(admin, msg.sender); admin = msg.sender; pendingAdmin = address(0);
    }
    function setRole(bytes32 role, address account, bool allowed) external onlyAdmin {
        if (role == ROLE_ENGINE) isEngine[account] = allowed;
        else if (role == ROLE_GRADER) isGrader[account] = allowed;
        else if (role == ROLE_REVIEWER) isReviewer[account] = allowed;
        else revert BadState();
        emit RoleSet(role, account, allowed);
    }
    function registerConfig(bytes32 configHash) external onlyAdmin {
        configRegistered[configHash] = true; emit ConfigRegistered(configHash);
    }
    /// @notice The model is withdrawn: no new AI grades under this configuration. Appeals are unaffected.
    function withdrawConfig(bytes32 configHash) external onlyAdmin {
        if (!configRegistered[configHash]) revert UnknownConfig();
        configWithdrawn[configHash] = true; emit ConfigWithdrawnEvt(configHash);
    }
    function openExam(bytes32 exam, uint64 appealWindow, uint64 decisionTime) external onlyAdmin {
        exams[exam] = Exam(appealWindow, decisionTime, true); emit ExamOpened(exam, appealWindow, decisionTime);
    }

    function _key(bytes32 exam, bytes32 answerId) internal pure returns (bytes32) {
        return keccak256(abi.encode(exam, answerId));
    }

    // ---- grading ----
    function recordAIGrade(bytes32 exam, bytes32 answerId, address student, bytes32 configHash,
                           bytes32 answerHash, bytes32 outputDigest, bytes32 aiScoreCommit) external {
        if (!isEngine[msg.sender]) revert NotEngine();
        if (!exams[exam].open) revert ExamClosed();
        if (!configRegistered[configHash]) revert UnknownConfig();
        if (configWithdrawn[configHash]) revert ConfigWithdrawn();
        if (student == address(0)) revert ZeroAddress();
        Answer storage a = answers[_key(exam, answerId)];
        if (a.state != State.None) revert BadState();
        a.state = State.AIGraded; a.aiScoreCommit = aiScoreCommit; a.student = student; a.engine = msg.sender;
        a.configHash = configHash; a.answerHash = answerHash; a.outputDigest = outputDigest;
        emit AIGradeRecorded(exam, answerId, student, configHash, answerHash, outputDigest, aiScoreCommit);
    }

    /// @notice The grader accepts the AI score or enters their own grade; the appeal window starts.
    function validate(bytes32 exam, bytes32 answerId, bytes32 gradeCommit) external {
        if (!isGrader[msg.sender]) revert NotGrader();
        Answer storage a = answers[_key(exam, answerId)];
        if (a.state != State.AIGraded) revert BadState();
        if (msg.sender == a.engine) revert SameAsEngine();
        a.state = State.Validated; a.gradeCommit = gradeCommit; a.grader = msg.sender; a.validatedAt = uint64(block.timestamp);
        emit GradeValidated(exam, answerId, msg.sender, gradeCommit);
    }

    // ---- appeals ----
    /// @param claimedDigest digest of a re-execution of the committed run, under the same salt (0 if none)
    function fileAppeal(bytes32 exam, bytes32 answerId, uint8 reason, bytes32 claimedDigest) external {
        Answer storage a = answers[_key(exam, answerId)];
        if (a.state != State.Validated) revert BadState();
        if (msg.sender != a.student) revert NotStudent();
        if (block.timestamp > a.validatedAt + exams[exam].appealWindow) revert WindowClosed();
        bool irr = claimedDigest != bytes32(0) && claimedDigest != a.outputDigest;
        a.state = State.Appealed; a.appealedAt = uint64(block.timestamp); a.irreproducible = irr;
        emit AppealFiled(exam, answerId, reason, claimedDigest, irr);
    }

    /// @notice A second human decides. An irreproducible answer cannot be upheld on its AI score:
    ///         the reviewer must enter a grade of their own (uphold = false).
    function decide(bytes32 exam, bytes32 answerId, bool uphold, bytes32 newGradeCommit, uint8 reason) external {
        if (!isReviewer[msg.sender]) revert NotReviewer();
        Answer storage a = answers[_key(exam, answerId)];
        if (a.state != State.Appealed) revert BadState();
        if (msg.sender == a.grader) revert SameAsGrader();
        if (block.timestamp > a.appealedAt + exams[exam].decisionTime) revert DecisionTimeOver();
        if (uphold && a.irreproducible) revert CannotUpholdIrreproducible();
        if (!uphold) a.gradeCommit = newGradeCommit;
        a.state = State.Final;
        emit AppealDecided(exam, answerId, msg.sender, uphold, a.gradeCommit, reason);
        emit GradeFinalised(exam, answerId, a.gradeCommit);
    }

    function escalate(bytes32 exam, bytes32 answerId) external {
        Answer storage a = answers[_key(exam, answerId)];
        if (a.state != State.Appealed) revert BadState();
        if (msg.sender != a.student) revert NotStudent();
        if (block.timestamp <= a.appealedAt + exams[exam].decisionTime) revert DecisionTimeNotOver();
        a.state = State.Escalated; emit AppealEscalated(exam, answerId);
    }

    function decideEscalation(bytes32 exam, bytes32 answerId, bytes32 newGradeCommit, uint8 reason) external onlyAdmin {
        Answer storage a = answers[_key(exam, answerId)];
        if (a.state != State.Escalated) revert BadState();
        a.gradeCommit = newGradeCommit; a.state = State.Final;
        emit EscalationDecided(exam, answerId, newGradeCommit, reason);
        emit GradeFinalised(exam, answerId, newGradeCommit);
    }

    /// @notice Anyone may close an answer whose appeal window passed without an appeal.
    function finalise(bytes32 exam, bytes32 answerId) external {
        Answer storage a = answers[_key(exam, answerId)];
        if (a.state != State.Validated) revert BadState();
        if (block.timestamp <= a.validatedAt + exams[exam].appealWindow) revert WindowOpen();
        a.state = State.Final; emit GradeFinalised(exam, answerId, a.gradeCommit);
    }

    // ---- views ----
    /// @notice True if (grade, salt) opens the official grade; reverts if the grade is not final yet.
    function verifyGrade(bytes32 exam, bytes32 answerId, uint8 grade, bytes32 salt) external view returns (bool) {
        Answer storage a = answers[_key(exam, answerId)];
        if (a.state != State.Final) revert BadState();
        if (grade > MAX_SCORE) revert ScoreOutOfRange();
        return keccak256(abi.encode(exam, answerId, grade, salt)) == a.gradeCommit;
    }
    function verifyAIScore(bytes32 exam, bytes32 answerId, uint8 score, bytes32 salt) external view returns (bool) {
        Answer storage a = answers[_key(exam, answerId)];
        if (a.state == State.None) revert BadState();
        if (score > MAX_SCORE) revert ScoreOutOfRange();
        return keccak256(abi.encode(exam, answerId, score, salt)) == a.aiScoreCommit;
    }
    function getAnswer(bytes32 exam, bytes32 answerId) external view returns (Answer memory) {
        return answers[_key(exam, answerId)];
    }
}
